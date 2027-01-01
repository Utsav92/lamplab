import sys, glob
from PIL import Image, ImageDraw
fs = sorted(glob.glob(sys.argv[1] + '/*.png'))
W = Image.new('RGB', (1920, 360 * ((len(fs) + 2) // 3)))
for i, f in enumerate(fs):
    im = Image.open(f).convert('RGB').resize((640, 360)); ImageDraw.Draw(im).text((8, 8), f[-10:-4], fill='white')
    W.paste(im, (i % 3 * 640, i // 3 * 360))
W.save(sys.argv[2])
