from rest_framework.pagination import PageNumberPagination


class StandardPagination(PageNumberPagination):
    """统一分页。参考站默认 30 条一页。"""

    page_size = 30
    page_size_query_param = "pageSize"
    max_page_size = 200

    def get_paginated_response(self, data):
        from rest_framework.response import Response

        return Response({
            "code": 0,
            "msg": "",
            "data": {
                "records": data,
                "total": self.page.paginator.count,
                "current": self.page.number,
                "pageSize": self.get_page_size(self.request),
            },
        })
