from rest_framework.response import Response
from rest_framework.views import APIView

from .catalog import KINDS
from .service import next_code


class BusinessCodeSuggestion(APIView):
    def get(self, request):
        kind = request.query_params.get('kind')
        if kind not in KINDS:
            return Response({'code': 1, 'msg': '未知业务编码类型。'}, status=400)
        return Response({'code': 0, 'msg': '', 'data': {'code': next_code(kind, request.query_params)}})
