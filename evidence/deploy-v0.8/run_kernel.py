from main import call
from kernel_client import KernelClient
client = KernelClient(call, **{'identity': 11666094906749812625, 'packed_width': 32, 'result_width': 18, 'two_ports': True})
print(client.run(0))
