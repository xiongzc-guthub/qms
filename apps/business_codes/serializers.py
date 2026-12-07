from django.db import IntegrityError, transaction
from rest_framework import serializers
from rest_framework.validators import UniqueValidator

from .catalog import MODELS
from .models import BusinessCode
from .service import next_code

DUPLICATE = '编码已在其他业务定义或主数据中使用。'


class BusinessCodeSerializerMixin:
    def code_definition(self):
        return MODELS[self.Meta.model._meta.label_lower]

    def get_fields(self):
        fields = super().get_fields()
        _, name = self.code_definition()
        field = fields[name]
        field.required = False
        field.allow_blank = True
        field.validators = [validator for validator in field.validators if not isinstance(validator, UniqueValidator)]
        return fields

    def save(self, **kwargs):
        kind, name = self.code_definition()
        value = self.validated_data.get(name)
        auto = self.instance is None and not value
        if self.instance is not None and value == '':
            raise serializers.ValidationError({name: ['编码不能为空。']})
        for _ in range(8 if auto else 1):
            code = next_code(kind, self.validated_data) if auto else value
            if code:
                owner = BusinessCode.objects.filter(pk=code.strip().lower()).first()
                if owner and not (self.instance and owner.owner_table == self.instance._meta.db_table
                                  and owner.owner_id == self.instance.pk):
                    if auto:
                        continue
                    raise serializers.ValidationError({name: [DUPLICATE]})
            try:
                with transaction.atomic():
                    return super().save(**({**kwargs, name: code} if code is not None else kwargs))
            except IntegrityError as error:
                cause = error.__cause__
                constraint = getattr(getattr(cause, 'diag', None), 'constraint_name', '')
                if constraint != 'business_code_registry_pkey' and 'business_code_registry.key' not in str(error):
                    raise
                if not auto:
                    raise serializers.ValidationError({name: [DUPLICATE]}) from error
        raise serializers.ValidationError({name: ['编码刚被占用，请重新生成或输入其他编码。']})
