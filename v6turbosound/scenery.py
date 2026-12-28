"""Generate a three-plane sunset; the fourth plane lights the meters."""
from math import sin
from random import Random


def font_data():
    return {
        " ": (0,)*7, "-": (0, 0, 0, 31, 0, 0, 0),
        "(": (2, 4, 8, 8, 8, 4, 2), ")": (8, 4, 2, 2, 2, 4, 8),
        "C": (15,16,16,16,16,16,15), "E": (31,16,16,30,16,16,31),
        "F": (31,16,16,30,16,16,16), "G": (15,16,16,23,17,17,15),
        "H": (17,17,17,31,17,17,17), "I": (14,4,4,4,4,4,14),
        "J": (7,2,2,2,2,18,12), "K": (17,18,20,24,20,18,17),
        "L": (16,16,16,16,16,16,31), "M": (17,27,21,21,17,17,17),
        "P": (30,17,17,30,16,16,16), "Q": (14,17,17,17,21,18,13),
        "V": (17,17,17,17,17,10,4), "W": (17,17,17,21,21,27,17),
        "X": (17,17,10,4,10,17,17), "Z": (31,1,2,4,8,16,31),
        "T": (31, 4, 4, 4, 4, 4, 4), "U": (17, 17, 17, 17, 17, 17, 14),
        "R": (30, 17, 17, 30, 20, 18, 17), "B": (30, 17, 17, 30, 17, 17, 30),
        "O": (14, 17, 17, 17, 17, 17, 14), "S": (15, 16, 16, 14, 1, 1, 30),
        "N": (17, 25, 25, 21, 19, 19, 17), "D": (30, 17, 17, 17, 17, 17, 30),
        "A": (14, 17, 17, 31, 17, 17, 17), "Y": (17, 17, 10, 4, 4, 4, 4),
        "1": (4, 12, 4, 4, 4, 4, 14), "2": (14, 17, 1, 2, 4, 8, 31),
        "0": (14, 17, 19, 21, 25, 17, 14), "3": (30, 1, 1, 14, 1, 1, 30),
        "4": (2, 6, 10, 18, 31, 2, 2), "5": (31, 16, 16, 30, 1, 1, 30),
        "6": (14, 16, 16, 30, 17, 17, 14), "7": (31, 1, 2, 4, 8, 8, 8),
        "8": (14, 17, 17, 14, 17, 17, 14), "9": (14, 17, 17, 15, 1, 1, 14),
    }


def label(text):
    font = font_data()
    text = text.upper().replace("_", " ").center(32)
    return bytes(value << 1 for c in text for value in (*reversed(font[c]), 0))


def screen(keys):
    font = font_data()
    pixels = [bytearray(256) for _ in range(256)]
    rng = Random(6)
    for _ in range(155):
        pixels[rng.randrange(98)][rng.randrange(256)] = rng.choice((1, 2, 7))
    for x in range(256):
        ridge = int(91 + 9*sin(x/17) + 5*sin(x/6) + 2*sin(x/2))
        for y in range(36, 112):
            if (x-128)**2 + (y-77)**2 < 41**2 and (y < 69 or y % 6 < 4):
                pixels[y][x] = 6 if y < 57 else 5 if y < 76 else 4
            if y >= ridge:
                pixels[y][x] = 2 if y == ridge else 1
        for y in range(112, 256):
            depth = y - 100
            if y in (112, 116, 122, 132, 148, 172, 206, 250) or (x-128)*3 % depth < 3:
                pixels[y][x] = 2

    def title(text, cx, top, scale, shadow=0):
        left = cx - (6*len(text)-1)*scale//2
        for i, letter in enumerate(text):
            for j, bits in enumerate(font[letter]):
                for k in range(5):
                    if bits & (16 >> k):
                        x = left + (6*i+k)*scale + (3-j if scale == 4 else 0)
                        for y in range(top+j*scale, top+(j+1)*scale):
                            color = shadow or (7 if j < 4 else 3)
                            pixels[y][x:x+scale] = bytes([color])*scale

    title("TURBOSOUND", 130, 11, 4, 4)
    title("TURBOSOUND", 128, 8, 4)
    for i, cx in enumerate((68, 188)):
        for y in range(119, 234):
            for x in range(cx-56, cx+56):
                pixels[y][x] = (3 if not i else 4) if y in (119, 233) or x in (cx-56, cx+55) else 0
        title(f"AY{i+1}", cx, 123, 2)
        for center in (cx-32, cx, cx+32):
            for step in range(15):
                color = 6 if step >= 13 else 5 if step >= 10 else 3+i
                for y in range(220-6*step, 224-6*step):
                    pixels[y][center-12:center+12] = bytes([color])*24
    for y in range(235, 256):
        pixels[y] = bytearray(256)
    for digit in range(keys):
        title(str(digit), 20 + digit*24, 237, 2)
    return bytes(sum(128 >> i for i in range(8) if row[x+i] & bit)
                 for bit in (8, 4, 2, 1) for x in range(0, 256, 8)
                 for row in reversed(pixels))
