"""Which language a lecture is in: German or English. Counts very common words of each in the transcript,
which is reliable for anything lecture-length; the transcription provider's own guess breaks a tie."""

import re

_DE = set("der die das und ist nicht ich wir sie es ein eine einen dem den des mit auf für von zu auch sich "
          "wenn dann aber oder wie was hier jetzt noch schon also nur sind haben hat wird werden kann können "
          "dass weil bei aus nach über unter diese dieser dieses man mal ja genau".split())
_EN = set("the and is are not we you it this that of to in on for with as be have has was were will can "
          "would should there here what which when then but or so if because they these those an at by "
          "from about just very do does going okay".split())
_NAMES = {"de": "de", "german": "de", "deutsch": "de", "en": "en", "english": "en"}
MIN_HITS = 20


def detect(text: str, provider_guess: str | None = None) -> str:
    """"de" or "en". Defaults to German, the language most lectures here are in."""
    words = re.findall(r"[a-zäöüß]+", text.lower())
    de = sum(w in _DE for w in words)
    en = sum(w in _EN for w in words)
    if de + en >= MIN_HITS and max(de, en) >= 2 * min(de, en):
        return "de" if de > en else "en"
    return _NAMES.get((provider_guess or "").strip().lower(), "de")
