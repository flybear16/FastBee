"""me.zhyd.oauth.model.AuthCallback (JustAuth 1.16.5): the query parameters a callback carries,
bound from the request by Spring.  A helper bean for the social login endpoints, kept beside the
services that use it."""

from __future__ import annotations

from fastbee.web.jackson import Field, JavaBean


class AuthCallback(JavaBean):
    __java_name__ = "me.zhyd.oauth.model.AuthCallback"

    __fields__ = (
        Field('code', 'String', None, 'code'),
        Field('auth_code', 'String', None, 'auth_code'),
        Field('state', 'String', None, 'state'),
        Field('authorization_code', 'String', None, 'authorization_code'),
        Field('oauth_token', 'String', None, 'oauth_token'),
        Field('oauth_verifier', 'String', None, 'oauth_verifier'),
    )
