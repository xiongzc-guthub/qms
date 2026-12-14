"""标准入站错误与审计约定共享的错误信息。"""


class InboundError(Exception):
    def __init__(self, status, code, detail, *, fields=None):
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.fields = fields or {}
        # 写入入站日志的安全说明；只允许固定文案、字段名和校验提示，不含取值。
        self.logged_reason = ''


def failure_reason(error, limit=200):
    """把错误整理成可持久化的一句排查说明。"""
    parts = [error.detail]
    for name, messages in list(error.fields.items())[:3]:
        if isinstance(messages, (list, tuple)):
            text = '；'.join(str(message) for message in messages[:2])
        else:
            text = str(messages)
        parts.append(f'{name}：{text}')
    reason = '（'.join([parts[0], '）'.join(parts[1:])]) if len(parts) > 1 else parts[0]
    return reason[:limit]