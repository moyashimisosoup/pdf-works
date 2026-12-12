import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
from pdf_works.core.smart_align.registration import register, aligned_preview
from pdf_works.core.smart_align.digits import normalize_digit, propose_number

ANCHORS = ((45,45,155,100),(350,65,465,120),(55,480,165,535),(350,600,465,655))


def fixture():
    im=np.full((720,520),255,np.uint8)
    for rect,label in zip(ANCHORS,("FORM A","ID BOX","Q 12","END 7")):
        x,y,xx,yy=rect
        cv2.rectangle(im,(x+4,y+4),(xx-5,yy-5),0,2)
        cv2.putText(im,label,(x+7,y+32),cv2.FONT_HERSHEY_SIMPLEX,.55,0,1,cv2.LINE_AA)
    return im


@pytest.mark.parametrize("rot,expected", [(0,0),(1,90),(2,180),(3,270)])
def test_rotation_and_translation(rot,expected):
    ref=fixture()
    shift=np.float32([[1,0,7],[0,1,-5]])
    scan=cv2.warpAffine(ref,shift,(520,720),borderValue=255)
    scan=np.ascontiguousarray(np.rot90(scan,rot))
    result=register(ref,scan,ANCHORS)
    assert result.reason=="proposal", result
    assert result.rotation_cw==expected
    output=aligned_preview(scan,ref.shape,result)
    assert np.mean(np.abs(output.astype(float)-ref))<1.5


def test_blank_or_wrong_form_is_not_accepted():
    ref=fixture()
    assert register(ref,np.full_like(ref,255),ANCHORS).matrix is None
    wrong=ref.copy()
    x,y,xx,yy=ANCHORS[-1]
    wrong[y:yy,x:xx]=255
    assert register(ref,wrong,ANCHORS).matrix is None


def test_blank_number_and_model_scores():
    roi=np.full((60,90),255,np.uint8)
    assert propose_number(roi,lambda _:None).text is None
    cv2.putText(roi,"7",(10,47),cv2.FONT_HERSHEY_SIMPLEX,1.5,0,3)
    def fake(tensor):
        assert tensor.shape==(1,1,28,28) and tensor.dtype==np.float32
        return np.eye(10)[7]
    result=propose_number(roi,fake)
    assert result.text=="7" and result.reason=="manual_review_required"
    assert propose_number(roi,lambda _:np.ones(10)/10).text is None
    assert normalize_digit(np.zeros((10,10),np.uint8)) is None


@pytest.mark.parametrize("angle,scale,turn", [(1.5,1.025,0),(-2.0,.97,2),(3,1.0,1)])
def test_combined_skew_scale_shift(angle,scale,turn):
    ref=fixture()
    transform=cv2.getRotationMatrix2D((259.5,359.5),angle,scale)
    transform[:,2]+=[8,-6]
    scan=cv2.warpAffine(ref,transform,(520,720),borderValue=255)
    scan=np.ascontiguousarray(np.rot90(scan,turn))
    result=register(ref,scan,ANCHORS)
    assert result.reason=="proposal",result
    assert result.rotation_cw==turn*90
    from pdf_works.core.smart_align.registration import _rotate
    _,r=_rotate(scan,turn*90)
    truth=np.vstack([transform,[0,0,1]])
    found=np.vstack([result.matrix,[0,0,1]])
    # Evaluate independent landmarks, not the fitted anchor centers.
    pts=np.array([[30,30,1],[490,35,1],[40,680,1],[480,680,1],[260,350,1]]).T
    err=(found@np.linalg.inv(r)@truth@pts-pts)[:2]
    assert np.linalg.norm(err,axis=0).max()<2.5


def test_auto_anchor_suggestions():
    from pdf_works.core.smart_align.anchors import suggest_anchors
    ref=fixture()
    roi=(220,190,300,250)
    anchors=suggest_anchors(ref,(roi,))
    assert len(anchors)==4
    assert all(not(max(x,roi[0])<min(xx,roi[2]) and max(y,roi[1])<min(yy,roi[3]))
               for x,y,xx,yy in anchors)
    result=register(ref,np.ascontiguousarray(np.rot90(ref,2)),anchors)
    assert result.rotation_cw==180
    with pytest.raises(ValueError):
        suggest_anchors(np.full_like(ref,255))


def test_reference_print_mask_and_blank_guard():
    from pdf_works.core.smart_align.digits import propose_with_reference
    reference=np.full((60,90),255,np.uint8)
    cv2.rectangle(reference,(3,3),(86,56),0,1)
    roi=reference.copy()
    cv2.putText(roi,"7",(35,43),cv2.FONT_HERSHEY_SIMPLEX,1.3,0,2)
    before=roi.copy()
    def fake(tensor):
        return np.eye(10)[7]
    result=propose_with_reference(roi,reference,fake)
    assert result.text=="7",result
    assert result.reason=="reference_filtered_review_required"
    assert np.array_equal(roi,before)
    assert propose_with_reference(reference,reference,fake).text is None


def test_dense_reference_print_abstains():
    from pdf_works.core.smart_align.digits import propose_with_reference
    reference=np.full((60,90),255,np.uint8)
    reference[:,::2]=0
    assert propose_with_reference(reference,reference,lambda _:np.eye(10)[1]).text is None
