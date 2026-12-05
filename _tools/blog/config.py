"""The site's fixed facts. Change them here and nowhere else."""

SITE = "https://vineetneo.com"
AUTHOR = "Vineet Maliakal"
AUTHOR_EMAIL = "vineetmaliakal@gmail.com"
SUBSTACK = "https://vineetneo.substack.com"
SAME_AS = [
    "https://x.com/vineetneo",
    "https://www.linkedin.com/in/vineetneo",
    "https://www.instagram.com/vineetneo/",
    "https://vineetneo.substack.com",
]
# The share card, drawn by _tools/make_share_image.py; the homepage's head names it and its alt text by hand.
DEFAULT_IMAGE = "/img/og-default.png"
# WhatsApp is widely reported to drop a link preview's picture over roughly 300 KB (make_share_image.py's MAX_BYTES).
MAX_SHARE_IMAGE_BYTES = 300_000
DEFAULT_IMAGE_ALT = ("Vineet Maliakal: “I've been flying drones since I was seven.” "
                     "Beside it, a photo of the AMOS tin shed in the early days.")
TIME_ZONE = "+05:30"

TITLE_SUFFIX = " · " + AUTHOR
MAX_HEAD_TITLE = 60
MAX_DESCRIPTION = 155
FEED_SIZE = 20
TEASER_PARAGRAPHS = 3

SOURCE_DIR = "_blog"
OUTPUT_DIR = "blog"
TEASER_DIR = "_tools/out"
