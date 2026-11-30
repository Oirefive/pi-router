import socket
from time import monotonic, sleep

deadline=monotonic()+4
while True:
    try:
        with socket.create_connection(("127.0.0.1",1053),timeout=0.3):
            break
    except OSError:
        if monotonic() >= deadline:
            raise
        sleep(0.05)
