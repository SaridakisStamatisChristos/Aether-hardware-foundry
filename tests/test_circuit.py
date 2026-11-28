import random
import pytest
from host.circuit import compile_expression

@pytest.mark.parametrize('width',[1,8,16,32,64])
def test_random_bitvector_semantics(width):
    mask=(1<<width)-1
    c=compile_expression('((a*b + c) ^ ~a) - (b & c) | a',width)
    r=random.Random(142)
    for _ in range(1000):
        a,b,d=[r.getrandbits(width) for _ in range(3)]
        assert c.evaluate(dict(a=a,b=b,c=d))==((((a*b+d)^~a)-(b&d)|a)&mask)


def test_wrap_before_shift_and_dedup():
    c=compile_expression('((a+b)>>1) ^ ((a+b)>>1)',8)
    assert len(c.nodes)==5 and c.evaluate(dict(a=255,b=1))==0
    assert compile_expression('(a+b)>>1',8).evaluate(dict(a=255,b=1))==0
    assert compile_expression('(a<<7)>>7',8).evaluate(dict(a=3))==1
    assert compile_expression('255*255',8).evaluate({})==1

@pytest.mark.parametrize('expr',['a/2','a//2','a**2','a%b','a<<b','a<<8','a>>-1','a+256','a+True','-1','a[0]','a.b','f(a)','a if b else c','__import__("os")','a and b','a==b','[a]','α','_a','', 'a+'*200+'a'])
def test_reject_unsupported(expr):
    with pytest.raises(ValueError): compile_expression(expr,8)


def test_generated_rtl_and_vectors():
    c=compile_expression('(a+b)*3',8)
    v=c.verilog(); tb=c.testbench(12)
    assert 'input wire [7:0] in_a' in v and "8'h3" in v
    assert v.count('wire [7:0] n')==5 and tb.count('$fatal')==12
    assert tb==c.testbench(12)
    with pytest.raises(ValueError): c.evaluate({'a':256,'b':0})
    with pytest.raises(ValueError): c.evaluate({'a':0,'b':0,'c':0})
    with pytest.raises(ValueError): c.testbench(0)

@pytest.mark.parametrize('width',[0,65,True,8.0])
def test_invalid_width(width):
    with pytest.raises(ValueError): compile_expression('a',width)


def test_cli_generation(tmp_path,monkeypatch):
    from host.circuit import main
    monkeypatch.setattr('sys.argv',['circuit','(a+b)>>1','--width','8','--out',str(tmp_path),'--vectors','5'])
    main()
    assert 'module generated_circuit' in (tmp_path/'generated_circuit.sv').read_text()
    assert (tmp_path/'tb_generated.sv').read_text().count('$fatal')==5


def test_resource_limits():
    with pytest.raises(ValueError,match='too many inputs'): compile_expression('+'.join('x'+str(i) for i in range(17)))
    # Balanced tree avoids depth guard and produces >256 unique nodes.
    leaves=[str(i) for i in range(150)]
    while len(leaves)>1: leaves=['('+ '+'.join(leaves[i:i+2])+')' for i in range(0,len(leaves),2)]
    with pytest.raises(ValueError,match='too many circuit nodes'): compile_expression(leaves[0])
    with pytest.raises(ValueError): compile_expression('a + ')
