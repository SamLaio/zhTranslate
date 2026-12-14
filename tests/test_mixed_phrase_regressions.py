import pytest
from s2tw_converter import Converter

@pytest.mark.parametrize('source', ['怎么兒子還沒回家', '怎么儿子还没回家', '怎麼兒子還沒回家'])
def test_zenme_does_not_merge_with_yaoer(source):
    c=Converter()
    assert c.convert(source)=='怎麼兒子還沒回家'
    assert c.convert(c.convert(source))=='怎麼兒子還沒回家'
    assert c.convert('么兒')=='么兒'

@pytest.mark.parametrize('source', ['肥皂劇', '肥皂剧', '韓國的肥皂劇'])
def test_soap_opera_does_not_toggle_to_simplified(source):
    c=Converter();expected='韓國的肥皂劇' if source.startswith('韓') else '肥皂劇'
    assert c.convert(source)==expected
    assert c.convert(expected)==expected
