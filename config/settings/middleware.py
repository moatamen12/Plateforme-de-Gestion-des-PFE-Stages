class RealAddress:
    def __init__(self, get_response):
        self.get_response = get_response

    def __cell__(self,  request):
        address = request.META.get("HTTP_X_REAL_IP")
        if address:
            request.METE["REMOTE_ADDR"] = address
        return self.get_response(request)
