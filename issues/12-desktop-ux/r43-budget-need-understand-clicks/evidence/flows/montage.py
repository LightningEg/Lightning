import sys
from PIL import Image
out, *files = sys.argv[1:]
ims = [Image.open(f).convert("RGB") for f in files]
h = max(i.height for i in ims); ims = [i.resize((int(i.width * h / i.height), h)) for i in ims]
m = Image.new("RGB", (sum(i.width for i in ims) + 10 * (len(ims) - 1), h), "white"); x = 0
for i in ims: m.paste(i, (x, 0)); x += i.width + 10
m.save(out)
