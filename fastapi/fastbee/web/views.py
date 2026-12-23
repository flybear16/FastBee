"""A view name a handler answers with, and what DispatcherServlet does with it: its only use in the
backend is BaseController.redirect, answered as a RedirectView."""

from __future__ import annotations

from fastbee.web import locale

REDIRECT_PREFIX = "redirect:"
DEFAULT_LOCALE = "zh-CN"  # Constants.DEFAULT_LOCALE, which SessionLocaleResolver falls back to


class View:
    """A ModelAndView that names its view: "redirect:/swagger-ui.html" is resolved to a RedirectView."""

    def __init__(self, name: str):
        self.name = name


def view_locale(request) -> str:
    """The Locale DispatcherServlet.render puts on the response: SessionLocaleResolver answers the
    locale of the request's session, else the default one; a lang request parameter went through
    LocaleChangeInterceptor first and set it for the request.  The exception of a part with invalid
    characters escapes here as it escapes the interceptor."""
    if request.getParameter("lang") is not None:
        return locale.to_language_tag(request.getParameter("lang"))
    return DEFAULT_LOCALE
