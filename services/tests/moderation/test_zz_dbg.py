from tests.moderation.test_content_reports import *
from tests.moderation.test_content_reports import _report,_resolve
from agora.modules.questions import rules as R
import inspect
def test_x(client, db, make_user):
    author, member, staff, other = (make_user() for _ in range(4))
    q=Question(author_id=author.id,title="A title",body="Bad words"); db.add(q); db.commit()
    V=[c for c in vars(R).values() if inspect.isclass(c) and hasattr(c,'sees_question')][0]
    def st(w):
        db.expire_all(); v=V(db,member.id); qq=db.get(Question,q.id)
        print(w,client.get(f"/v1/questions/{q.id}",headers=auth(member)).status_code,qq.status, v.author_active(author.id), v.sees_person(author.id,False), author.id in v.blocked, author.id in v.muted,v.in_audience(qq))
    st("start")
    rid=_report(client, member, q.id, "question").json()["id"]; st("reported")
    _resolve(client, staff, rid, "remove_content"); st("removed")
    act = db.scalars(select(ModAction)).one()
    ap = mod.file_appeal(db, author.id, act.id, "please")
    print(mod.decide_appeal(db, ap.id, other.id, True)); db.commit(); st("back")
    assert 0
