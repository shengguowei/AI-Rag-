from PIL import Image, ImageDraw, ImageFont

size = 256
img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
draw = ImageDraw.Draw(img)
draw.rounded_rectangle((12, 12, size - 12, size - 12), radius=54, fill=(37, 99, 235, 255))
draw.rounded_rectangle((12, 12, size - 12, size - 12), radius=54, outline=(30, 64, 175, 255), width=3)
font = None
for path in (r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf"):
    try:
        font = ImageFont.truetype(path, 92)
        break
    except OSError:
        pass
text = "KB"
box = draw.textbbox((0, 0), text, font=font)
w, h = box[2] - box[0], box[3] - box[1]
draw.text(((size - w) / 2 - box[0], (size - h) / 2 - box[1] - 4), text, font=font, fill="white")
img.save(r"packaging\icon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.save(r"packaging\icon.png")
print("icon written")
