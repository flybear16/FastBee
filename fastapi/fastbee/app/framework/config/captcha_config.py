"""com.fastbee.framework.config.CaptchaConfig (springboot/fastbee-framework/src/main/java/com/fastbee/framework/config/CaptchaConfig.java), with KaptchaTextCreator.java and kaptcha 2.3.3's DefaultTextCreator and DefaultKaptcha.

Two kaptcha producers are beans.  ``captchaProducer`` writes four characters of kaptcha's default
alphabet; ``captchaProducerMath`` writes a product, a whole-number division, a sum or a
difference as ``"6*3=?@18"``, the answer behind the ``@``.  The text is what a login checks, so
its shapes are Java's; the draws use ``random.Random`` where Java uses ``Random`` and ``SystemRandom``
where it uses ``SecureRandom``.

The image is drawn with Pillow in the layout kaptcha gives these two beans: a gradient from
light gray to white, centered glyphs with a shadow, two noise curves (character captcha only) and
a one-pixel border.  It is not pixel for pixel: Java2D's ripple and shadow filters are not
reproduced, and two Java images of one text differ anyway.  A recorded deviation
(docs/architecture.md).
"""

from __future__ import annotations

import functools
import io
import random
import subprocess
from collections.abc import Sequence

from PIL import Image, ImageDraw, ImageFilter, ImageFont

_secure = random.SystemRandom()  # Java's SecureRandom

_SCALE = 2  # the image is drawn this many times larger and reduced, for Java2D's antialiasing
_NOISE_AREAS = ((0.1, 0.1, 0.25, 0.25), (0.1, 0.25, 0.5, 0.9))  # kaptcha's two noise curves


class DefaultTextCreator:
    """kaptcha's DefaultTextCreator: charLength characters of its alphabet, SecureRandom."""

    DEFAULT_CHAR_STRING = "abcde2345678gfynmnpwx"

    def __init__(self, charLength: int = 5) -> None:
        self.charLength = charLength

    def getText(self) -> str:
        return "".join(_secure.choice(self.DEFAULT_CHAR_STRING) for _ in range(self.charLength))


class KaptchaTextCreator:
    """The math text: x and y below 10, one of *, /, +, - chosen at random."""

    CNUMBERS = "0,1,2,3,4,5,6,7,8,9,10".split(",")

    def __init__(self, charLength: int = 6) -> None:
        self.charLength = charLength  # kaptcha sets it; the text does not use it

    def getText(self) -> str:
        draw = random.Random()
        x = draw.randint(0, 9)
        y = draw.randint(0, 9)
        operand = draw.randint(0, 2)
        if operand == 0:
            result, text = x * y, [self.CNUMBERS[x], "*", self.CNUMBERS[y]]
        elif operand == 1:
            if x != 0 and y % x == 0:
                result, text = y // x, [self.CNUMBERS[y], "/", self.CNUMBERS[x]]
            else:
                result, text = x + y, [self.CNUMBERS[x], "+", self.CNUMBERS[y]]
        elif x >= y:
            result, text = x - y, [self.CNUMBERS[x], "-", self.CNUMBERS[y]]
        else:
            result, text = y - x, [self.CNUMBERS[y], "-", self.CNUMBERS[x]]
        return "".join([*text, "=@", str(result)])


@functools.lru_cache(maxsize=None)
def _font_file(name: str) -> str | None:
    """The file fontconfig gives a font family, which is the file Java's new Font(name) uses."""
    try:
        found = subprocess.run(
            ["fc-match", "-f", "%{file}", name], capture_output=True, text=True, timeout=5
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    return found if found.endswith((".ttf", ".otf", ".ttc")) else None


def _font(name: str, size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in filter(None, (_font_file(name), name)):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def _cubic(
    start: tuple[float, float], control: tuple[float, float], end: tuple[float, float], steps: int = 200
) -> list[tuple[float, float]]:
    """The points of the quadratic curve kaptcha's noise follows (its two inner points coincide)."""
    points = []
    for step in range(steps + 1):
        t = step / steps
        u = 1 - t
        points.append(
            (
                u * u * start[0] + 2 * u * t * control[0] + t * t * end[0],
                u * u * start[1] + 2 * u * t * control[1] + t * t * end[1],
            )
        )
    return points


class DefaultKaptcha:
    """The producer of one captcha type: its text creator, its fonts and its drawing settings."""

    def __init__(
        self,
        textCreator: DefaultTextCreator | KaptchaTextCreator,
        *,
        fontSize: int = 40,
        fontColor: tuple[int, ...] = (0, 0, 0),
        fontNames: Sequence[str] = ("Arial", "Courier"),
        charSpace: int = 2,
        width: int = 200,
        height: int = 50,
        border: bool = True,
        borderColor: tuple[int, ...] = (0, 0, 0),
        noise: bool = True,
        noiseColor: tuple[int, ...] = (0, 255, 0),
    ) -> None:
        self.textCreator = textCreator
        self.fontSize = fontSize
        self.fontColor = fontColor
        self.fonts = [_font(name, fontSize * _SCALE) for name in fontNames]
        self.charSpace = charSpace
        self.width = width
        self.height = height
        self.border = border
        self.borderColor = borderColor
        self.noise = noise
        self.noiseColor = noiseColor

    def createText(self) -> str:
        return self.textCreator.getText()

    def createImage(self, text: str) -> bytes:
        """The image as a JPEG, as ImageIO.write(image, "jpg", stream) writes it."""
        size = (self.width * _SCALE, self.height * _SCALE)
        glyphs = Image.new("L", size, 0)  # the glyphs' coverage: their shape, and their shadow once blurred
        drawer = ImageDraw.Draw(glyphs)
        fonts = [_secure.choice(self.fonts) for _ in text]
        advances = [drawer.textlength(char, font=font) for char, font in zip(text, fonts)]
        gap = self.charSpace * _SCALE
        x = (size[0] - sum(advances) - gap * (len(text) - 1)) / 2
        baseline = (size[1] - sum(fonts[0].getmetrics())) / 2 + fonts[0].getmetrics()[0]
        for char, font, advance in zip(text, fonts, advances):
            drawer.text((x, baseline), char, font=font, fill=255, anchor="ls")
            x += advance + gap
        # DefaultBackground: a gradient from light gray at the top left to white at the bottom right
        shade = Image.new("RGB", (1, size[1]))
        shade.putdata([(round(200 + 55 * row / (size[1] - 1)),) * 3 for row in range(size[1])])
        image = shade.resize(size)
        # ShadowGimpy: the glyphs' blurred copy, 5 pixels to the right, under the glyphs
        shadow = Image.new("L", size, 0)
        shadow.paste(glyphs.filter(ImageFilter.GaussianBlur(5 * _SCALE)), (5 * _SCALE, 0))
        image = Image.composite(Image.new("RGB", size, (0, 0, 0)), image, shadow)
        image = Image.composite(Image.new("RGB", size, self.fontColor), image, glyphs)
        if self.noise:  # DefaultNoise: a curve through four random points, 3 pixels wide
            noise = ImageDraw.Draw(image)
            for (
                one,
                two,
                three,
                four,
            ) in _NOISE_AREAS:  # from near (one, two) of the image to near (three, four)
                start = (one * size[0], two * size[1])
                control = (_secure.randrange(size[0]), _secure.randrange(size[1]))
                end = (
                    three * size[0] * (1 + _secure.random()),
                    four * size[1] * (0.5 + _secure.random() / 2),
                )
                noise.line(_cubic(start, control, end), fill=self.noiseColor, width=3 * _SCALE)
        if self.border:  # drawBox: a line of the border thickness just inside each edge
            ImageDraw.Draw(image).rectangle(
                [0, 0, size[0] - 1, size[1] - 1], outline=self.borderColor, width=_SCALE
            )
        buffer = io.BytesIO()
        image.resize((self.width, self.height), Image.LANCZOS).save(buffer, format="JPEG", quality=75)
        return buffer.getvalue()


def getKaptchaBean() -> DefaultKaptcha:
    """@Bean("captchaProducer"): the character captcha."""
    return DefaultKaptcha(DefaultTextCreator(charLength=4), fontSize=38, width=160, height=60)


def getKaptchaBeanMath() -> DefaultKaptcha:
    """@Bean("captchaProducerMath"): the arithmetic captcha; white noise with NoNoise draws nothing."""
    return DefaultKaptcha(
        KaptchaTextCreator(charLength=6),
        fontSize=35,
        fontColor=(0, 0, 255),
        charSpace=3,
        width=160,
        height=60,
        borderColor=(105, 179, 90),
        noise=False,
        noiseColor=(255, 255, 255),
    )
