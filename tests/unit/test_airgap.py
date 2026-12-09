"""Unit tests for the in-process air gap (no outside network is ever contacted)."""
import socket

import pytest

from harness_core.airgap import AirGap, AirGapError, air_gap, is_local_host


@pytest.mark.parametrize("host", [
    None, "", "localhost", "LOCALHOST", "127.0.0.1", "::1", "[::1]", "10.1.2.3", "192.168.0.5", "172.16.4.4",
    "169.254.1.1", "0.0.0.0", "host.containers.internal", "host.docker.internal", b"localhost",
])
def test_local_hosts_are_allowed(host):
    assert is_local_host(host) is True


@pytest.mark.parametrize("host", ["example.com", "huggingface.co", "8.8.8.8", "1.1.1.1", "api.openai.com", b"example.org"])
def test_outside_hosts_are_refused(host):
    assert is_local_host(host) is False


def test_lookup_of_an_outside_host_is_blocked_and_recorded():
    with air_gap() as gate:
        with pytest.raises(socket.gaierror):
            socket.getaddrinfo("example.invalid-but-public.com", 443)
        assert gate.blocked == ["example.invalid-but-public.com"]


def test_connect_to_an_outside_address_is_blocked_and_recorded_once():
    with air_gap() as gate:
        for _ in range(2):
            sock = socket.socket()
            try:
                with pytest.raises(AirGapError):
                    sock.connect(("8.8.8.8", 53))
            finally:
                sock.close()
        assert gate.blocked == ["8.8.8.8"]


def test_connect_ex_reports_an_error_code_instead_of_raising():
    with air_gap() as gate:
        sock = socket.socket()
        try:
            assert sock.connect_ex(("8.8.8.8", 53)) != 0
        finally:
            sock.close()
        assert gate.blocked == ["8.8.8.8"]


def test_loopback_connection_still_works():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    try:
        with air_gap() as gate:
            client = socket.create_connection(server.getsockname())
            client.close()
            assert gate.blocked == []
    finally:
        server.close()


def test_originals_come_back_after_the_block_even_when_it_raises():
    before = (socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex)
    with pytest.raises(RuntimeError), air_gap():
        assert socket.getaddrinfo is not before[0]
        raise RuntimeError("boom")
    assert (socket.getaddrinfo, socket.socket.connect, socket.socket.connect_ex) == before


def test_airgap_class_can_be_used_directly():
    gate = AirGap()
    assert gate.blocked == []
    with gate, pytest.raises(socket.gaierror):
        socket.getaddrinfo("some-public-host.example.net", 80)
    assert gate.blocked == ["some-public-host.example.net"]
