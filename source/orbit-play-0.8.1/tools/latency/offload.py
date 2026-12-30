# Checksums and segments made by the kernel, as network.py passes packets by hand.
import socket,fcntl,struct,array,sys
s=socket.socket()
for c in (0x17,0x1f,0x24,0x2c):
    v=array.array('B',struct.pack('II',c,0)); 
    try: fcntl.ioctl(s,0x8946,struct.pack('16sP',sys.argv[1].encode(),v.buffer_info()[0]))
    except OSError as e: print(hex(c),e)
