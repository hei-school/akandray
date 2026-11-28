from .i18n import LANGS, translate


class LanguageMiddleware:
    """Choisit la langue : celle du compte, sinon le cookie, sinon le malgache."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        lang = None
        if getattr(request, "user", None) is not None and request.user.is_authenticated:
            lang = request.user.language
        if lang not in LANGS:
            lang = request.COOKIES.get("lang")
        if lang not in LANGS:
            lang = "mg"
        request.lang = lang
        response = self.get_response(request)
        response.headers.setdefault("Content-Language", lang)
        return response


def lang_context(request):
    lang = getattr(request, "lang", "mg")
    return {"lang": lang, "other_lang": "fr" if lang == "mg" else "mg", "_": lambda s: translate(s, lang)}
