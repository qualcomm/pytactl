# Copyright (c) 2026 Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause

"""Reconnecting to a debug board that went away under an open handle.

A board that is unplugged, or whose USB hub re-enumerates, leaves every handle
opened at startup stale. Each transport is made to fail one write the way it
does when that happens, and the tests check that the port is reopened, the
write retried once, and nothing the client set is lost on the way.
"""

import errno
import sys
import types
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import MagicMock, call

import pexpect
import pytest
import usb.core
from conftest import make_usb_device
from pyftdi.ftdi import FtdiError
from pyftdi.gpio import GpioException
from pyftdi.usbtools import UsbToolsError

from pytactl import debugboard, service

Board = debugboard.Board

# mock_hardware replaces these with fakes for every test; keep the real ones.
PsocPort = debugboard.PsocPort
Pic32cxPort = debugboard.Pic32cxPort

NO_DEVICE = "UsbError: [Errno 19] No such device (it may have been disconnected)"


class Controllers(list):
    """Stands in for GpioAsyncController: every call makes a new mock."""

    configure_error = None
    write_error = None

    def __call__(self):
        controller = MagicMock(name=f"gpio{len(self)}")
        controller.configure.side_effect = self.configure_error
        controller.write.side_effect = self.write_error
        self.append(controller)
        return controller


@pytest.fixture
def controllers(monkeypatch):
    made = Controllers()
    monkeypatch.setattr(debugboard, "GpioAsyncController", made)
    monkeypatch.setattr(debugboard.UsbTools, "flush_cache", MagicMock())
    return made


def ftdi_board(config_dir, patch_usb_find, serial="S1"):
    patch_usb_find(
        make_usb_device(Board.ID_VENDOR_FTDI, Board.ID_PRODUCT_FTDI, serial, "anything")
    )
    return Board.create_board(serial, config_dir)


# --- FTDI ------------------------------------------------------------------


def test_ftdi_port_reconnects_and_retries(controllers):
    port = debugboard.FtdiPort("C", "SER")
    port.write(0x05)
    old = controllers[0]
    old.write.side_effect = FtdiError(NO_DEVICE)

    port.write(0x07)

    # Closing must not reset the port, which would release the outputs.
    old.close.assert_called_once_with(freeze=True)
    debugboard.UsbTools.flush_cache.assert_called_once_with()
    new = controllers[1]
    new.configure.assert_called_once_with(
        "ftdi://::SER/3", direction=0xFF, initial=0x07
    )
    new.write.assert_called_once_with(0x07)
    assert port.gpio is new


def test_ftdi_reconnect_does_not_reinitialise_pins(
    prepared_configs, patch_usb_find, controllers
):
    board = ftdi_board(prepared_configs[0], patch_usb_find)
    pin = next(p for p in board.pins.values() if p.port)
    port = pin.port
    values = {k: p.value for k, p in board.pins.items()}
    made = len(controllers)
    port.gpio.write.side_effect = FtdiError(NO_DEVICE)

    new_value = 0 if int(pin.value) else 1
    pin.set(new_value)

    # One new controller, brought up already driving every pin of the port
    # as last set, then the one retried write. No pin was set back to its
    # initial value on the way.
    assert len(controllers) == made + 1
    new = controllers[-1]
    assert new.configure.call_args.kwargs["initial"] == port.status
    new.write.assert_called_once_with(port.status)
    assert bool(port.status & pin.pin_number_mask) == bool(new_value)
    assert {k: p.value for k, p in board.pins.items()} == {
        **values,
        **{k: new_value for k, p in board.pins.items() if p is pin},
    }


def test_ftdi_port_retries_only_once(controllers):
    port = debugboard.FtdiPort("A", "SER")
    # The reopened port fails too.
    controllers.write_error = FtdiError(NO_DEVICE)
    controllers[0].write.side_effect = FtdiError(NO_DEVICE)

    with pytest.raises(FtdiError):
        port.write(0x01)
    assert len(controllers) == 2


def test_ftdi_port_recovers_on_a_later_write(controllers):
    """The device is still gone at the first reconnect and back by the next
    request: that request reconnects instead of failing for good."""
    port = debugboard.FtdiPort("A", "SER")
    controllers[0].write.side_effect = FtdiError(NO_DEVICE)
    controllers.configure_error = UsbToolsError("No USB device matches URL")

    with pytest.raises(UsbToolsError):
        port.write(0x01)

    # pyftdi refuses to write through a controller that never connected.
    controllers[1].write.side_effect = GpioException("Not connected")
    controllers.configure_error = None
    port.write(0x03)

    controllers[2].write.assert_called_once_with(0x03)
    assert port.gpio is controllers[2]


def test_service_reports_a_board_that_is_still_gone(
    prepared_configs, patch_usb_find, controllers, monkeypatch
):
    board = ftdi_board(prepared_configs[0], patch_usb_find)
    executor = ThreadPoolExecutor(max_workers=1)
    monkeypatch.setitem(service.boards, "S1", board)
    monkeypatch.setitem(service.executors, "S1", executor)
    for controller in controllers:
        controller.write.side_effect = FtdiError(NO_DEVICE)
    controllers.configure_error = UsbToolsError("No USB device matches URL")

    try:
        r = service.app.test_client().put("/S1/quick/powerOn")
    finally:
        executor.shutdown(wait=True)

    assert r.status_code == 500
    assert "No USB device matches URL" in r.get_json()["message"]


# --- Bughopper V1 ----------------------------------------------------------


def test_bughopper_v1_reconnects(patch_usb_find, monkeypatch):
    vid, pid = Board.ID_VENDOR_FTDI, Board.ID_PRODUCT_BUGHOPPER_V1
    old = make_usb_device(vid, pid, "S3")
    patch_usb_find(old)
    board = Board.create_board("S3", "./tac_configs")
    old.ctrl_transfer.side_effect = usb.core.USBError(
        "No such device", errno=errno.ENODEV
    )
    new = make_usb_device(vid, pid, "S3")
    finds = []
    monkeypatch.setattr(
        debugboard.usb.core, "find", lambda **kw: finds.append(kw) or new
    )

    board.powerOff()

    assert finds == [{"idVendor": vid, "idProduct": pid, "serial_number": "S3"}]
    assert new.ctrl_transfer.call_count == 1
    assert board.usb_device is new


def test_bughopper_v1_reports_a_board_that_is_still_gone(patch_usb_find, monkeypatch):
    old = make_usb_device(Board.ID_VENDOR_FTDI, Board.ID_PRODUCT_BUGHOPPER_V1, "S3")
    patch_usb_find(old)
    board = Board.create_board("S3", "./tac_configs")
    old.ctrl_transfer.side_effect = usb.core.USBError(
        "No such device", errno=errno.ENODEV
    )
    patch_usb_find(None)

    with pytest.raises(debugboard.TACException, match="No USB device found for S3"):
        board.powerOff()


# --- Bughopper V2 ----------------------------------------------------------


def install_fake_hid(monkeypatch, *devices):
    module = types.ModuleType("hid")

    class HIDException(Exception):
        pass

    module.HIDException = HIDException
    module.Device = MagicMock(side_effect=list(devices))
    monkeypatch.setitem(sys.modules, "hid", module)
    monkeypatch.setattr(debugboard, "hid", module, raising=False)
    return module


def bughopper_v2(patch_usb_find, serial):
    patch_usb_find(
        make_usb_device(
            Board.ID_VENDOR_BUGHOPPER_V2, Board.ID_PRODUCT_BUGHOPPER_V2, serial
        )
    )
    return Board.create_board(serial, "./tac_configs")


def test_bughopper_v2_opens_by_serial(patch_usb_find, monkeypatch):
    hid = install_fake_hid(monkeypatch, MagicMock(name="hid_device"))
    board = bughopper_v2(patch_usb_find, "S7")

    hid.Device.assert_called_once_with(
        Board.ID_VENDOR_BUGHOPPER_V2, Board.ID_PRODUCT_BUGHOPPER_V2, serial="S7"
    )
    assert board.usb_device.serial_number == "S7"


def test_bughopper_v2_reconnects(patch_usb_find, monkeypatch):
    old, new = MagicMock(name="old"), MagicMock(name="new")
    hid = install_fake_hid(monkeypatch, old, new)
    board = bughopper_v2(patch_usb_find, "S8")
    old.write.side_effect = hid.HIDException("hid_write: device disconnected")

    board.powerOff()

    old.close.assert_called_once_with()
    assert (
        hid.Device.call_args_list
        == [
            call(
                Board.ID_VENDOR_BUGHOPPER_V2, Board.ID_PRODUCT_BUGHOPPER_V2, serial="S8"
            )
        ]
        * 2
    )
    new.write.assert_called_once_with(
        bytes([0x00, board.CMD_GPIO, board.POWER_DISABLE_BIT, board.POWER_DISABLE_BIT])
    )


# --- serial boards (PSoC, PIC32CX) ----------------------------------------


class Ttys:
    """The serial layer: comports() lists ``ports``, Serial() opens mocks."""

    def __init__(self, monkeypatch, serial_number):
        self.serial_number = serial_number
        self.ports = ["/dev/ttyACM0"]
        self.opened = []
        self.spawns = []
        monkeypatch.setattr(
            debugboard.serial.tools.list_ports, "comports", self.comports
        )
        monkeypatch.setattr(debugboard.serial, "Serial", self.open)
        monkeypatch.setattr(debugboard.fdpexpect, "fdspawn", self.spawn)

    def comports(self):
        return [
            types.SimpleNamespace(device=d, serial_number=self.serial_number)
            for d in self.ports
        ]

    def open(self, device, baudrate, timeout):
        connection = MagicMock(name=device)
        connection.port = device
        connection.is_open = True
        self.opened.append(connection)
        return connection

    def spawn(self, connection):
        spawn = MagicMock(name=f"spawn{len(self.spawns)}")
        spawn.isalive.return_value = True
        self.spawns.append(spawn)
        return spawn


def test_psoc_port_reconnects_to_the_new_tty(monkeypatch):
    ttys = Ttys(monkeypatch, "P1")
    port = PsocPort("P1")
    ttys.spawns[0].send.side_effect = OSError(errno.EIO, "Input/output error")
    # The re-enumerated board came back under a new name.
    ttys.ports = ["/dev/ttyACM3"]

    port.write(1, 5)

    assert [c.port for c in ttys.opened] == ["/dev/ttyACM0", "/dev/ttyACM3"]
    ttys.opened[0].close.assert_called_once_with()
    assert ttys.spawns[1].send.call_args_list == [call("\r"), call("pin 1 5\r")]


def test_psoc_port_does_not_reconnect_on_timeout(monkeypatch):
    """A timeout means the firmware did not answer, not that the tty went."""
    ttys = Ttys(monkeypatch, "P1")
    port = PsocPort("P1")
    ttys.spawns[0].expect.side_effect = pexpect.TIMEOUT("no CMD prompt")

    with pytest.raises(pexpect.TIMEOUT):
        port.call_method("devicePower", "on")
    assert len(ttys.opened) == 1


def test_psoc_port_recovers_on_a_later_command(monkeypatch):
    ttys = Ttys(monkeypatch, "P1")
    port = PsocPort("P1")
    ttys.spawns[0].send.side_effect = OSError(errno.EIO, "Input/output error")
    ttys.ports = []

    with pytest.raises(debugboard.TACException, match="No serial port found for P1"):
        port.write(1, 5)
    # Nothing is left to write through: the old descriptor number may belong
    # to another tty by now.
    assert port.connection is None

    ttys.ports = ["/dev/ttyACM1"]
    port.write(0, 5)

    assert ttys.spawns[0].send.call_count == 1
    assert ttys.spawns[1].send.call_args_list == [call("\r"), call("pin 0 5\r")]


def test_pic32cx_port_reconnects(monkeypatch):
    ttys = Ttys(monkeypatch, "PIC1")
    port = Pic32cxPort("PIC1")
    ttys.opened[0].write.side_effect = OSError(errno.EIO, "Input/output error")
    ttys.ports = ["/dev/ttyACM2"]

    port.write(1, 16)

    # The new port is cleared with "echo 1", as at startup, before the retry.
    assert ttys.opened[1].port == "/dev/ttyACM2"
    assert ttys.opened[1].write.call_args_list == [
        call(b"echo 1\n"),
        call(b"CONF:DIG:ON 1 (@016)\n"),
    ]
