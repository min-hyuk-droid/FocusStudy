class MethodOverrideMiddleware:
    """Android HttpURLConnection 은 PATCH 를 보낼 수 없어 POST + 'X-HTTP-Method-Override: PATCH' 로 보낸다.
    이 헤더가 붙은 POST 만 PATCH 로 바꾼다 (다른 메소드로는 바꾸지 않음)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.method == 'POST' and request.META.get('HTTP_X_HTTP_METHOD_OVERRIDE', '').upper() == 'PATCH':
            request.method = 'PATCH'
        return self.get_response(request)
