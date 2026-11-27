from django import forms
from .models import AdvertiserRequest
class AdvertiserForm(forms.ModelForm):
    class Meta:
        model = AdvertiserRequest
        fields = ['company','contact_name','email','website','budget','format','message']
        widgets = {'message':forms.Textarea(attrs={'rows':4,'placeholder':'Опишите продукт, аудиторию и желаемый формат размещения.'})}
