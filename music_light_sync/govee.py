"""Local, opt-in whole-device color commands for LAN-capable Govee lights."""

import ipaddress
import json
import socket

PALETTES = {
    "christmas": ((255, 0, 0), (0, 230, 0), (255, 185, 65)),
    "winter": ((0, 85, 255), (110, 205, 255), (255, 255, 255)),
}


def normalize_ips(values):
    """Prevent accidental remote transmission to public/invalid addresses."""
    if not isinstance(values, list):
        raise ValueError("lights must be a list of IPv4 addresses")
    addresses = []
    for value in values:
        ip = ipaddress.IPv4Address(str(value))
        if not ip.is_private or ip.is_loopback or ip.is_unspecified or ip.is_multicast:
            raise ValueError("Govee devices must use private LAN IPv4 addresses")
        if str(ip) not in addresses:
            addresses.append(str(ip))
    return addresses


class GoveeController:
    def __init__(self, addresses):
        self.addresses = normalize_ips(addresses)
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send_color(self, rgb):
        """Govee LAN colorwc payload. Not all models implement this API."""
        red, green, blue = (int(channel) for channel in rgb)
        payload = json.dumps({
            "msg": {
                "cmd": "colorwc",
                "data": {
                    "color": {"r": red, "g": green, "b": blue},
                    "colorTemInKelvin": 0,
                },
            }
        }).encode("utf-8")
        for ip in self.addresses:
            self.udp.sendto(payload, (ip, 4003))

    def close(self):
        self.udp.close()
