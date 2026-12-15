
from flask import Flask, render_template, request, redirect, url_for, flash, g, session
import sqlite3, os
from pathlib import Path
from datetime import datetime

BASE = Path(__file__).resolve().parent
DB_PATH = os.environ.get("HCARE_DB", str(BASE / "hcare.db"))
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "change-this-demo-secret")
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax")

DEMO_ROLES = {
    "hospital": {"label": "병원 의료진", "allowed": {"dashboard","patients","institutions","staff","transitions","vitals","reports","pending","guardians","claims","subscriptions","audit","guardian_portal","care_portal"}},
    "care": {"label": "요양기관 종사자", "allowed": {"dashboard","patients","transitions","vitals","reports","pending","care_portal"}},
    "guardian": {"label": "보호자", "allowed": {"guardian_portal","care_portal"}},
    "admin": {"label": "플랫폼 관리자", "allowed": {"dashboard","institutions","staff","subscriptions","claims","audit"}},
}

@app.before_request
def require_demo_role():
    endpoint = request.endpoint or ""
    if endpoint in {"login", "logout", "static", "health"}:
        return None
    role = session.get("demo_role")
    if not role:
        return redirect(url_for("login"))
    if endpoint not in DEMO_ROLES[role]["allowed"] and endpoint not in {"seed"}:
        flash("현재 역할에서는 해당 메뉴에 접근할 수 없습니다.", "error")
        return redirect(url_for("dashboard" if role != "guardian" else "guardian_portal"))
    return None

@app.context_processor
def inject_role():
    role = session.get("demo_role")
    return {"demo_role": role, "demo_role_label": DEMO_ROLES.get(role, {}).get("label", "미로그인")}

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        role = request.form.get("role")
        if role not in DEMO_ROLES:
            flash("역할을 선택해 주세요.", "error")
            return redirect(url_for("login"))
        session.clear()
        session["demo_role"] = role
        flash(f"{DEMO_ROLES[role]['label']} 데모 화면으로 접속했습니다.")
        return redirect(url_for("guardian_portal" if role == "guardian" else "dashboard"))
    return render_template("login.html", title="역할 선택")

@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/guardian")
def guardian_portal():
    rows = db().execute("""SELECT r.*, p.patient_name, t.discharge_at, g.guardian_name
      FROM report_share rs JOIN sbar_report r ON rs.report_id=r.report_id
      JOIN guardian g ON rs.guardian_id=g.guardian_id
      JOIN care_transition t ON r.transition_id=t.transition_id
      JOIN patient p ON t.patient_id=p.patient_id
      WHERE r.status='APPROVED' ORDER BY rs.sent_at DESC""").fetchall()
    return render_template("guardian_portal.html", rows=rows, title="보호자 케어 리포트")

@app.route("/care")
def care_portal():
    c = db()
    rows = c.execute("""SELECT t.*,p.patient_name,src.inst_name AS from_name,dst.inst_name AS to_name
      FROM care_transition t JOIN patient p ON t.patient_id=p.patient_id
      JOIN institution src ON t.from_inst_id=src.inst_id JOIN institution dst ON t.to_inst_id=dst.inst_id
      ORDER BY t.transition_id DESC""").fetchall()
    return render_template("care_portal.html", rows=rows, title="요양기관 업무")


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB_PATH)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db

@app.teardown_appcontext
def close_db(error=None):
    conn = g.pop("db", None)
    if conn is not None: conn.close()

def init_db():
    conn = sqlite3.connect(DB_PATH)
    conn.executescript((BASE / "schema.sql").read_text(encoding="utf-8"))
    conn.commit()
    conn.close()

def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

@app.template_filter("money")
def money(v):
    return f"{int(v or 0):,}원"

@app.route("/")
def dashboard():
    c = db()
    stats = {
      "patients": c.execute("SELECT COUNT(*) FROM patient").fetchone()[0],
      "transitions": c.execute("SELECT COUNT(*) FROM care_transition").fetchone()[0],
      "waiting": c.execute("SELECT COUNT(*) FROM sbar_report WHERE status IN ('DRAFT','REVIEW')").fetchone()[0],
      "alerts": c.execute("SELECT COUNT(*) FROM sbar_report WHERE news2_at_creation >= 5 AND status <> 'APPROVED'").fetchone()[0],
      "claims": c.execute("SELECT COALESCE(SUM(amount_at_claim),0) FROM fee_claim").fetchone()[0]
    }
    reports = c.execute("""SELECT r.*, p.patient_name, t.discharge_at, i.inst_name
      FROM sbar_report r JOIN care_transition t ON r.transition_id=t.transition_id
      JOIN patient p ON t.patient_id=p.patient_id JOIN institution i ON t.to_inst_id=i.inst_id
      ORDER BY r.created_at DESC LIMIT 8""").fetchall()
    return render_template("dashboard.html", stats=stats, reports=reports, title="대시보드")

@app.route("/patients", methods=["GET","POST"])
def patients():
    c=db()
    if request.method=="POST":
        c.execute("INSERT INTO patient(patient_name,birth_date,phone,sex) VALUES(?,?,?,?)",
          (request.form["name"],request.form["birth"],request.form.get("phone"),request.form.get("sex") or None))
        c.commit(); flash("환자를 등록했습니다."); return redirect(url_for("patients"))
    rows=c.execute("SELECT * FROM patient ORDER BY patient_id DESC").fetchall()
    return render_template("patients.html", rows=rows, title="환자 관리")

@app.route("/institutions", methods=["GET","POST"])
def institutions():
    c=db()
    if request.method=="POST":
        c.execute("INSERT INTO institution(inst_name,inst_type,phone,address) VALUES(?,?,?,?)",
          (request.form["name"],request.form["type"],request.form.get("phone"),request.form.get("address")))
        c.commit(); flash("기관을 등록했습니다."); return redirect(url_for("institutions"))
    rows=c.execute("SELECT * FROM institution ORDER BY inst_id DESC").fetchall()
    return render_template("institutions.html", rows=rows, title="기관 관리")

@app.route("/staff", methods=["GET","POST"])
def staff():
    c=db()
    if request.method=="POST":
        c.execute("INSERT INTO staff(inst_id,staff_name,job_title,license_no,phone) VALUES(?,?,?,?,?)",
          (request.form["inst_id"],request.form["name"],request.form["job"],request.form.get("license"),request.form.get("phone")))
        c.commit(); flash("의료진을 등록했습니다."); return redirect(url_for("staff"))
    rows=c.execute("""SELECT s.*,i.inst_name FROM staff s JOIN institution i ON s.inst_id=i.inst_id
                      ORDER BY s.staff_id DESC""").fetchall()
    inst=c.execute("SELECT * FROM institution ORDER BY inst_name").fetchall()
    return render_template("staff.html", rows=rows, institutions=inst, title="의료진 관리")

@app.route("/transitions", methods=["GET","POST"])
def transitions():
    c=db()
    if request.method=="POST":
        c.execute("""INSERT INTO care_transition(patient_id,from_inst_id,to_inst_id,discharge_at,consent_at,prev_transition_id,note)
          VALUES(?,?,?,?,?,?,?)""",(request.form["patient_id"],request.form["from_inst_id"],request.form["to_inst_id"],
          request.form["discharge_at"],request.form.get("consent_at") or None,request.form.get("prev_transition_id") or None,request.form.get("note")))
        c.commit(); flash("퇴원·전원 연계를 등록했습니다."); return redirect(url_for("transitions"))
    rows=c.execute("""SELECT t.*,p.patient_name, a.inst_name AS from_name,b.inst_name AS to_name
      FROM care_transition t JOIN patient p ON t.patient_id=p.patient_id
      JOIN institution a ON t.from_inst_id=a.inst_id JOIN institution b ON t.to_inst_id=b.inst_id
      ORDER BY t.transition_id DESC""").fetchall()
    return render_template("transitions.html", rows=rows,
      patients=c.execute("SELECT * FROM patient").fetchall(),
      institutions=c.execute("SELECT * FROM institution").fetchall(),
      previous=c.execute("SELECT * FROM care_transition ORDER BY transition_id DESC").fetchall(), title="퇴원·전원 연계")

@app.route("/vitals", methods=["GET","POST"])
def vitals():
    c=db()
    if request.method=="POST":
        c.execute("""INSERT INTO vital_sign(patient_id,measured_by,measured_at,route,temperature,spo2,pulse,respiration,systolic,diastolic,consciousness,oxygen_support)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",(request.form["patient_id"],request.form.get("staff_id") or None,
        request.form.get("measured_at") or now(),request.form.get("route"),float(request.form["temperature"]) if request.form.get("temperature") else None,
        int(request.form["spo2"]) if request.form.get("spo2") else None,int(request.form["pulse"]) if request.form.get("pulse") else None,
        int(request.form["respiration"]) if request.form.get("respiration") else None,int(request.form["systolic"]) if request.form.get("systolic") else None,
        int(request.form["diastolic"]) if request.form.get("diastolic") else None,request.form.get("consciousness"),1 if request.form.get("oxygen_support") else 0))
        c.commit(); flash("바이탈 측정값을 저장했습니다."); return redirect(url_for("vitals"))
    rows=c.execute("""SELECT v.*,p.patient_name,s.staff_name FROM vital_sign v JOIN patient p ON v.patient_id=p.patient_id
      LEFT JOIN staff s ON v.measured_by=s.staff_id ORDER BY measured_at DESC LIMIT 100""").fetchall()
    return render_template("vitals.html", rows=rows, patients=c.execute("SELECT * FROM patient").fetchall(),
      staff=c.execute("SELECT * FROM staff").fetchall(), title="바이탈 기록")

@app.route("/reports", methods=["GET","POST"])
def reports():
    c=db()
    if request.method=="POST":
        cur=c.execute("""INSERT INTO sbar_report(transition_id,direction,s_text,b_text,a_objective,news2_at_creation,status,created_at)
          VALUES(?,?,?,?,?,?,?,?)""",(request.form["transition_id"],request.form["direction"],request.form["s"],request.form["b"],
          request.form["a"],int(request.form["news2"]),request.form.get("status","REVIEW"),now()))
        rid=cur.lastrowid
        for n,item in enumerate([x.strip() for x in request.form.get("pending","").splitlines() if x.strip()],1):
            c.execute("INSERT INTO pending_item(report_id,item_no,item_text) VALUES(?,?,?)",(rid,n,item))
        c.execute("INSERT INTO audit_log(report_id,action,action_at,after_value) VALUES(?,?,?,?)",(rid,"CREATE",now(),"보고서 생성"))
        c.commit(); flash("SBAR 보고서 초안을 저장했습니다. 승인 전에는 보호자에게 발송되지 않습니다."); return redirect(url_for("reports"))
    rows=c.execute("""SELECT r.*,p.patient_name,t.transition_id,src.inst_name AS from_name,dst.inst_name AS to_name
      FROM sbar_report r JOIN care_transition t ON r.transition_id=t.transition_id JOIN patient p ON t.patient_id=p.patient_id
      JOIN institution src ON t.from_inst_id=src.inst_id JOIN institution dst ON t.to_inst_id=dst.inst_id
      ORDER BY r.created_at DESC""").fetchall()
    trans=c.execute("""SELECT t.*,p.patient_name FROM care_transition t JOIN patient p ON t.patient_id=p.patient_id
      ORDER BY t.transition_id DESC""").fetchall()
    return render_template("reports.html", rows=rows, transitions=trans, title="SBAR 보고서")

@app.route("/reports/<int:rid>/approve", methods=["POST"])
def approve_report(rid):
    c=db()
    staff_id=request.form.get("staff_id")
    clinical=request.form.get("clinical","").strip()
    recommendation=request.form.get("recommendation","").strip()
    if not staff_id or not clinical or not recommendation:
        flash("승인자, 임상 평가(A), 권고(R)를 모두 입력해야 승인할 수 있습니다.","error")
        return redirect(url_for("reports"))
    old=c.execute("SELECT status FROM sbar_report WHERE report_id=?",(rid,)).fetchone()
    if not old: flash("보고서를 찾을 수 없습니다.","error"); return redirect(url_for("reports"))
    c.execute("""UPDATE sbar_report SET a_clinical=?,r_text=?,approved_by=?,approved_at=?,status='APPROVED'
                 WHERE report_id=?""",(clinical,recommendation,staff_id,now(),rid))
    c.execute("INSERT INTO audit_log(report_id,staff_id,action,action_at,before_value,after_value) VALUES(?,?,?,?,?,?)",
              (rid,staff_id,"APPROVE",now(),old["status"],"APPROVED"))
    c.commit(); flash("의료진 승인 완료. 이제 보호자 공유가 가능합니다."); return redirect(url_for("reports"))

@app.route("/reports/<int:rid>/share", methods=["POST"])
def share_report(rid):
    c=db()
    r=c.execute("SELECT status FROM sbar_report WHERE report_id=?",(rid,)).fetchone()
    if not r or r["status"]!="APPROVED":
        flash("승인된 보고서만 보호자에게 발송할 수 있습니다.","error"); return redirect(url_for("reports"))
    gid=request.form["guardian_id"]
    c.execute("INSERT OR REPLACE INTO report_share(report_id,guardian_id,sent_at,channel) VALUES(?,?,?,'APP')",(rid,gid,now()))
    c.commit(); flash("보호자 공유 이력을 저장했습니다."); return redirect(url_for("reports"))

@app.route("/guardians", methods=["GET","POST"])
def guardians():
    c=db()
    if request.method=="POST":
        cur=c.execute("INSERT INTO guardian(guardian_name,guardian_phone) VALUES(?,?)",(request.form["name"],request.form["phone"]))
        gid=cur.lastrowid
        if request.form.get("patient_id"):
            c.execute("INSERT INTO patient_guardian(patient_id,guardian_id,relationship,consent_at) VALUES(?,?,?,?)",
              (request.form["patient_id"],gid,request.form["relationship"],now()))
        c.commit(); flash("보호자를 등록했습니다."); return redirect(url_for("guardians"))
    rows=c.execute("""SELECT g.*,p.patient_name,pg.relationship FROM guardian g
      LEFT JOIN patient_guardian pg ON g.guardian_id=pg.guardian_id LEFT JOIN patient p ON pg.patient_id=p.patient_id
      ORDER BY g.guardian_id DESC""").fetchall()
    return render_template("guardians.html", rows=rows, patients=c.execute("SELECT * FROM patient").fetchall(), title="보호자 관리")

@app.route("/pending")
def pending():
    rows=db().execute("""SELECT pi.*,r.report_id,p.patient_name FROM pending_item pi
      JOIN sbar_report r ON pi.report_id=r.report_id JOIN care_transition t ON r.transition_id=t.transition_id
      JOIN patient p ON t.patient_id=p.patient_id ORDER BY pi.completed_at IS NULL DESC, r.created_at DESC""").fetchall()
    return render_template("pending.html", rows=rows, title="미완료 항목")

@app.route("/pending/<int:rid>/<int:no>/complete", methods=["POST"])
def complete_pending(rid,no):
    c=db(); c.execute("UPDATE pending_item SET completed_at=? WHERE report_id=? AND item_no=?",(now(),rid,no)); c.commit()
    flash("완료 처리했습니다."); return redirect(url_for("pending"))

@app.route("/claims", methods=["GET","POST"])
def claims():
    c=db()
    if request.method=="POST":
        trans=c.execute("SELECT status FROM sbar_report WHERE transition_id=? AND status='APPROVED' LIMIT 1",(request.form["transition_id"],)).fetchone()
        if not trans: flash("승인된 SBAR가 있는 연계만 청구 등록할 수 있습니다.","error"); return redirect(url_for("claims"))
        fee=c.execute("SELECT default_amount FROM fee_code WHERE fee_code=?",(request.form["fee_code"],)).fetchone()
        c.execute("INSERT INTO fee_claim(transition_id,fee_code,amount_at_claim,claim_status,claimed_at) VALUES(?,?,?,'PREPARED',?)",
          (request.form["transition_id"],request.form["fee_code"],int(request.form.get("amount") or fee["default_amount"]),now()))
        c.commit(); flash("수가청구 내역을 저장했습니다."); return redirect(url_for("claims"))
    rows=c.execute("""SELECT f.*,fc.fee_name,t.patient_id,p.patient_name FROM fee_claim f
      JOIN fee_code fc ON f.fee_code=fc.fee_code JOIN care_transition t ON f.transition_id=t.transition_id
      JOIN patient p ON t.patient_id=p.patient_id ORDER BY f.claimed_at DESC""").fetchall()
    trans=c.execute("""SELECT DISTINCT t.transition_id,p.patient_name FROM care_transition t JOIN patient p ON t.patient_id=p.patient_id
      JOIN sbar_report r ON r.transition_id=t.transition_id WHERE r.status='APPROVED'""").fetchall()
    codes=c.execute("SELECT * FROM fee_code").fetchall()
    return render_template("claims.html", rows=rows, transitions=trans, codes=codes, title="수가청구")

@app.route("/subscriptions", methods=["GET","POST"])
def subscriptions():
    c=db()
    if request.method=="POST":
        c.execute("""INSERT INTO subscription(inst_id,guardian_id,plan_name,monthly_amount,start_date,end_date)
          VALUES(?,?,?,?,?,?)""",(request.form.get("inst_id") or None,request.form.get("guardian_id") or None,
          request.form["plan"],int(request.form["amount"]),request.form["start"],request.form.get("end") or None))
        c.commit(); flash("구독을 등록했습니다."); return redirect(url_for("subscriptions"))
    rows=c.execute("""SELECT s.*,i.inst_name,g.guardian_name FROM subscription s
      LEFT JOIN institution i ON s.inst_id=i.inst_id LEFT JOIN guardian g ON s.guardian_id=g.guardian_id
      ORDER BY s.sub_id DESC""").fetchall()
    return render_template("subscriptions.html", rows=rows, institutions=c.execute("SELECT * FROM institution").fetchall(),
      guardians=c.execute("SELECT * FROM guardian").fetchall(), title="구독 관리")

@app.route("/audit")
def audit():
    rows=db().execute("""SELECT a.*,r.report_id,p.patient_name,s.staff_name FROM audit_log a
      JOIN sbar_report r ON a.report_id=r.report_id JOIN care_transition t ON r.transition_id=t.transition_id
      JOIN patient p ON t.patient_id=p.patient_id LEFT JOIN staff s ON a.staff_id=s.staff_id
      ORDER BY action_at DESC LIMIT 200""").fetchall()
    return render_template("audit.html", rows=rows, title="감사로그")

@app.route("/seed")
def seed():
    c=db()
    if c.execute("SELECT COUNT(*) FROM institution").fetchone()[0] == 0:
        c.execute("INSERT INTO institution(inst_name,inst_type,phone) VALUES('한빛대학병원','ACUTE','02-0000-0000')")
        c.execute("INSERT INTO institution(inst_name,inst_type,phone) VALUES('늘봄방문간호','VISITING_NURSE','02-1111-1111')")
        c.execute("INSERT INTO patient(patient_name,birth_date,phone,sex) VALUES('김○○','1944-03-12','010-0000-0000','F')")
        c.execute("INSERT INTO staff(inst_id,staff_name,job_title,license_no) VALUES(1,'정다은','의사','DEMO-DR-001')")
        c.execute("INSERT INTO staff(inst_id,staff_name,job_title,license_no) VALUES(2,'이간호','간호사','DEMO-RN-001')")
        c.execute("INSERT INTO guardian(guardian_name,guardian_phone) VALUES('김보호자','010-1111-1111')")
        c.execute("INSERT INTO patient_guardian(patient_id,guardian_id,relationship,consent_at) VALUES(1,1,'자녀',?)",(now(),))
        c.execute("INSERT INTO care_transition(patient_id,from_inst_id,to_inst_id,discharge_at,consent_at,note) VALUES(1,1,2,?,?,?)",(now(),'2026-12-15 09:00:00','가상 시연 데이터'))
        c.execute("INSERT INTO vital_sign(patient_id,measured_by,measured_at,route,temperature,spo2,pulse,respiration,systolic,diastolic,consciousness) VALUES(1,2,?,'방문간호',38.2,92,104,20,118,72,'명료')",(now(),))
        c.execute("INSERT INTO fee_code(fee_code,fee_name,default_amount) VALUES('CARE001','퇴원 연계 관리',45000)")
        c.execute("INSERT INTO sbar_report(transition_id,direction,s_text,b_text,a_objective,news2_at_creation,status,created_at) VALUES(1,'CARE_TO_HOSPITAL','38.2℃ 발열, SpO₂ 92%','폐렴 퇴원 3일차','NEWS 2 상승 관찰, 의료진 평가 필요',6,'REVIEW',?)",(now(),))
        c.execute("INSERT INTO pending_item(report_id,item_no,item_text) VALUES(1,1,'흉부 X-ray 확인')")
        c.execute("INSERT INTO audit_log(report_id,staff_id,action,action_at,after_value) VALUES(1,2,'CREATE',?,'시연 데이터 생성')",(now(),))
        c.commit()
    return redirect(url_for("dashboard"))

@app.route("/health")
def health():
    return {"status":"ok","database":"SQLite","tables":14}

# Render/Gunicorn imports this module without executing __main__.
init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
