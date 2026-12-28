import streamlit as st
import streamlit.components.v1 as components
import requests
import time
import json
import re
import io
import base64
from PIL import Image
from datetime import datetime, timezone, timedelta

# ===== 優先從 Streamlit Secrets 讀取網址與 API 密鑰 =====
APPS_SCRIPT_URL = st.secrets["APPS_SCRIPT_URL"]
API_SECRET = st.secrets["API_SECRET"]
# ========================================================

st.set_page_config(page_title="大甲高中電子巡堂系統", page_icon="🏫", layout="wide")

def api_post(payload, timeout=20):
    req_data = dict(payload)
    req_data["api_secret"] = API_SECRET
    return requests.post(APPS_SCRIPT_URL, json=req_data, timeout=timeout)

def compress_image_to_base64(uploaded_file, max_width=1024, quality=75):
    if uploaded_file is None:
        return ""
    try:
        img = Image.open(uploaded_file)
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        w, h = img.size
        if w > max_width:
            img = img.resize((max_width, int(h * (max_width / w))), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality, optimize=True)
        return base64.b64encode(buf.getvalue()).decode("utf-8")
    except Exception:
        return ""

def strip_photos_for_draft(records_dict):
    clean = {}
    for loc, rec in records_dict.items():
        r_copy = dict(rec)
        r_copy.pop("photo_b64", None)
        clean[loc] = r_copy
    return clean

def format_friendly_error(raw_msg):
    msg = str(raw_msg)
    if "API 密鑰" in msg or "未授權" in msg:
        return "⚠️ **系統安全驗證失敗**：請確認 Streamlit Secrets 的 `API_SECRET` 與 Apps Script 一致。"
    return f"⚠️ **系統訊息**：{msg}"

def class_sort_key(loc):
    m = re.match(r"(\d+)年(\d+)班", str(loc))
    return (0, int(m.group(1)), int(m.group(2)), "") if m else (1, 999, 999, str(loc))

def get_greeting_by_time(dt):
    h = dt.hour
    if 5 <= h < 12:
        return "早安", "美好的一天，感謝您守護校園安全，巡堂辛苦了！"
    elif 12 <= h < 18:
        return "午安", "下午巡堂留意補充水分，感謝您的用心與付出！"
    return "晚安", "天色已晚，巡堂請注意腳步與安全，辛苦您了！"

def render_drag_and_drop_schedule_preview(managers, schedule):
    """互動式 HTML5 拖拉班表看板（可拖拉主管卡片至週一～週五上下午預覽）"""
    mgr_cards = "".join([
        f'<div class="mgr-chip" draggable="true" data-id="{m["user_id"]}" data-name="{m["name"]}">{m["name"]}<span class="role-tag">{m.get("role","")}</span></div>'
        for m in managers
    ])
    days = [("mon", "週一"), ("tue", "週二"), ("wed", "週三"), ("thu", "週四"), ("fri", "週五")]
    mgr_name_map = {m["user_id"]: m["name"] for m in managers}

    cells_html = ""
    for d_key, d_label in days:
        for slot_key, slot_label in [("am", "上午"), ("pm", "下午")]:
            k = f"{d_key}_{slot_key}"
            assigned = schedule.get(k, [])
            chips = "".join([
                f'<div class="assigned-chip" data-id="{uid}" onclick="this.remove()">{mgr_name_map.get(uid, uid[:6])} ✕</div>'
                for uid in assigned
            ])
            cells_html += f'<div class="drop-zone" data-slot="{k}"><div class="zone-title">{d_label} {slot_label}</div><div class="zone-body">{chips}</div></div>'

    html = f"""
    <style>
      body {{ font-family: -apple-system, 'Microsoft JhengHei', sans-serif; margin: 0; padding: 8px; }}
      .pool {{ display: flex; flex-wrap: wrap; gap: 8px; padding: 10px; background: #f1f5f9; border-radius: 10px; margin-bottom: 12px; border: 2px dashed #94a3b8; }}
      .mgr-chip {{ background: #2563eb; color: white; padding: 6px 12px; border-radius: 20px; font-weight: 700; cursor: grab; font-size: 14px; user-select: none; }}
      .role-tag {{ font-size: 11px; opacity: 0.85; margin-left: 4px; }}
      .grid {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 8px; }}
      .drop-zone {{ background: #ffffff; border: 2px solid #cbd5e1; border-radius: 10px; min-height: 92px; padding: 6px; }}
      .drop-zone.over {{ border-color: #2563eb; background: #eff6ff; }}
      .zone-title {{ font-size: 13px; font-weight: 800; color: #1e293b; border-bottom: 1px solid #e2e8f0; padding-bottom: 4px; margin-bottom: 6px; text-align: center; }}
      .assigned-chip {{ background: #10b981; color: white; padding: 4px 8px; border-radius: 14px; font-size: 12px; font-weight: 700; margin: 3px 0; cursor: pointer; display: inline-block; margin-right: 4px; }}
      .hint {{ font-size: 12px; color: #64748b; margin-top: 8px; }}
    </style>
    <div style="font-size:13px; font-weight:700; color:#334155; margin-bottom:6px;">拖拉預覽區：把藍色主管方塊拖進下方格子（點綠色方塊可移除）</div>
    <div class="pool" id="pool">{mgr_cards}</div>
    <div class="grid">{cells_html}</div>
    <div class="hint">※ 上方為視覺拖拉排班看板；若要正式寫入雲端試算表，請直接在下方對應格子勾選後按「💾 儲存班表」。</div>
    <script>
      let dragId = '';
      let dragName = '';
      document.querySelectorAll('.mgr-chip').forEach(el => {{
        el.addEventListener('dragstart', e => {{
          dragId = el.dataset.id;
          dragName = el.dataset.name;
        }});
      }});
      document.querySelectorAll('.drop-zone').forEach(zone => {{
        zone.addEventListener('dragover', e => {{ e.preventDefault(); zone.classList.add('over'); }});
        zone.addEventListener('dragleave', () => zone.classList.remove('over'));
        zone.addEventListener('drop', e => {{
          e.preventDefault();
          zone.classList.remove('over');
          if (!dragId) return;
          const body = zone.querySelector('.zone-body');
          if ([...body.querySelectorAll('.assigned-chip')].some(c => c.dataset.id === dragId)) return;
          const chip = document.createElement('div');
          chip.className = 'assigned-chip';
          chip.dataset.id = dragId;
          chip.innerText = dragName + ' ✕';
          chip.onclick = () => chip.remove();
          body.appendChild(chip);
        }});
      }});
    </script>
    """
    components.html(html, height=310)

tw_tz = timezone(timedelta(hours=8))
now = datetime.now(tw_tz)
weekday_map = {0: "一", 1: "二", 2: "三", 3: "四", 4: "五", 5: "六", 6: "日"}
weekday_str = weekday_map[now.weekday()]

PERIOD_OPTIONS = [
    "早自習", "第1節", "第2節", "第3節", "第4節",
    "午休", "第5節", "打掃時間",
    "第6節", "第7節", "第8節", "放學後", "下課休息"
]
ISSUE_OPTIONS = ["窗簾未開", "學生打球", "電燈未關", "電扇未關", "冷氣未關", "門未關"]

def get_default_period(dt):
    mins = dt.hour * 60 + dt.minute
    if mins < 8 * 60 + 10: return "早自習"
    elif mins < 9 * 60: return "第1節"
    elif mins < 9 * 60 + 10: return "下課休息"
    elif mins < 10 * 60: return "第2節"
    elif mins < 10 * 60 + 10: return "下課休息"
    elif mins < 11 * 60: return "第3節"
    elif mins < 11 * 60 + 10: return "下課休息"
    elif mins < 12 * 60: return "第4節"
    elif mins < 13 * 60 + 5: return "午休"
    elif mins < 13 * 60 + 55: return "第5節"
    elif mins < 14 * 60 + 10: return "打掃時間"
    elif mins < 15 * 60: return "第6節"
    elif mins < 15 * 60 + 10: return "下課休息"
    elif mins < 16 * 60: return "第7節"
    elif mins < 16 * 60 + 10: return "下課休息"
    elif mins < 17 * 60: return "第8節"
    return "放學後"

defaults = {
    "started": False, "user": None, "admin_pwd_cache": "", "show_welcome": False,
    "patrol_step": "fill", "submit_done": False, "last_submit_result": None,
    "temp_records": {}, "pending_edit": None, "reset_form_after_add": False,
    "period_initialized": False, "teachers_cache": None, "last_saved_json": "{}",
    "last_save_time": None, "last_save_label": "尚未儲存", "last_activity_time": None,
    "idle_logged_out": False, "idle_timeout_minutes": 10,
    "form_period": get_default_period(now), "form_loc_type": "🏫 班級",
    "form_grade": 1, "form_class": 1, "form_area": "",
    "form_status": "✅ 正常無狀況", "form_issues": [], "form_other": "",
    "form_note": "", "photo_widget_key": 0,
}
for k, v in defaults.items():
    if k not in st.session_state:
        st.session_state[k] = v

def auto_save_draft_if_needed(force=False):
    if st.session_state.user is None:
        return
    clean_records = strip_photos_for_draft(st.session_state.temp_records)
    current_json = json.dumps(clean_records, ensure_ascii=False, sort_keys=True)
    now_ts = time.time()
    need_time = (st.session_state.last_save_time is None) or (now_ts - st.session_state.last_save_time >= 5)
    if force or (current_json != st.session_state.last_saved_json and need_time):
        try:
            res = api_post({"action": "save_draft", "username": st.session_state.user["username"], "records": clean_records}, timeout=8)
            if res.status_code == 200 and res.json().get("status") == "success":
                st.session_state.last_saved_json = current_json
                st.session_state.last_save_time = now_ts
                st.session_state.last_save_label = datetime.now(tw_tz).strftime("%H:%M:%S")
        except Exception:
            pass

if st.session_state.user is not None:
    now_ts = time.time()
    idle_limit_sec = int(st.session_state.get("idle_timeout_minutes", 10)) * 60
    if st.session_state.last_activity_time is not None and (now_ts - st.session_state.last_activity_time > idle_limit_sec):
        auto_save_draft_if_needed(force=True)
        st.session_state.user = None
        st.session_state.admin_pwd_cache = ""
        st.session_state.started = False
        st.session_state.temp_records = {}
        st.session_state.idle_logged_out = True
        st.rerun()
    else:
        st.session_state.last_activity_time = now_ts

with st.sidebar:
    st.header("👓 閱讀字體設定")
    base_font_size = st.slider("全站文字大小 (px)", min_value=18, max_value=36, value=22, step=2)

    page_mode = "📝 電子巡堂作業"
    if st.session_state.user:
        perm_level = st.session_state.user.get("perm_level", "normal")
        features = st.session_state.user.get("features", {})

        menu_items = ["📝 電子巡堂作業"]
        # 【完全分開】系統管理後台 與 LINE 設定各自獨立判斷
        if features.get("admin_panel"):
            menu_items.append("🛠️ 系統管理後台")
        if features.get("line_panel") or perm_level == "super":
            menu_items.append("💬 LINE 設定與提醒紀錄")
        if perm_level == "super" or features.get("edit_templates"):
            menu_items.append("✉️ 編修導師訊息文字")
        if features.get("edit_teachers"):
            menu_items.append("👩‍🏫 編修導師資料")
        if features.get("add_user"):
            menu_items.append("➕ 新增帳號")
        if features.get("security_audit") or perm_level == "super":
            menu_items.append("🔐 資安與稽核管理")
        if perm_level == "super" or features.get("manage_permissions"):
            menu_items.append("🛡️ 權限管理")

        if len(menu_items) > 1:
            st.divider()
            level_label_map = {"super": "👑 最高權限選單", "high": "🔑 高權限選單", "netadmin": "🛠️ 網管選單", "staff": "📋 教學組選單"}
            st.markdown(f"### {level_label_map.get(perm_level, '📌 功能選單')}")
            page_mode = st.radio("切換頁面", menu_items, label_visibility="collapsed")

st.markdown(f"""
<style>
.block-container {{ max-width: 1120px !important; padding-top: 4.5rem !important; padding-left: 2rem !important; padding-right: 2rem !important; }}
.school-title {{ font-size: clamp(24px, 3.4vw, 42px) !important; font-weight: 900 !important; white-space: nowrap !important; margin: 0 0 6px 0 !important; }}
.school-subtitle {{ font-size: clamp(20px, 2.2vw, 28px) !important; font-weight: 700 !important; color: #4a5568 !important; margin: 0 0 18px 0 !important; }}
html, body, p, li, div[data-testid="stMarkdownContainer"] p {{ font-size: {base_font_size}px !important; line-height: 1.6 !important; }}
.stButton > button {{ font-size: {base_font_size}px !important; font-weight: 700 !important; padding: 0.7rem 1rem !important; border-radius: 12px !important; }}
.start-btn button {{ font-size: 36px !important; padding: 1.3rem 1.5rem !important; border-radius: 18px !important; font-weight: 900 !important; }}
.footer-credit {{ text-align: center; color: #718096; font-size: 16px !important; margin-top: 36px; padding-top: 14px; border-top: 1px solid #e2e8f0; }}
.floating-logout-anchor + div[data-testid="stButton"] {{ position: fixed !important; top: 56px !important; right: 24px !important; z-index: 99999 !important; width: auto !important; }}
.floating-logout-anchor + div[data-testid="stButton"] > button {{ background-color: #ffffff !important; color: #c53030 !important; border: 2px solid #c53030 !important; border-radius: 999px !important; font-size: 18px !important; font-weight: 800 !important; }}
</style>
""", unsafe_allow_html=True)

def render_live_hero_clock():
    components.html("""
    <div style="text-align:center; background:#eef4ff; border:3px solid #2b6cb0; border-radius:20px; padding:32px 16px; margin:8px 0; font-family: -apple-system, 'Microsoft JhengHei', sans-serif;">
        <div id="live-date" style="font-size:28px; color:#2c5282; font-weight:700; margin-bottom:10px;">載入中...</div>
        <div id="live-time" style="font-size:68px; color:#1a365d; font-weight:900; letter-spacing:3px; line-height:1.1;">--:--:--</div>
    </div>
    <script>
      function updateClock() {
        const now = new Date();
        const tw = new Date(now.toLocaleString("en-US", { timeZone: "Asia/Taipei" }));
        document.getElementById('live-date').innerText = `${tw.getFullYear()} 年 ${String(tw.getMonth()+1).padStart(2,'0')} 月 ${String(tw.getDate()).padStart(2,'0')} 日（星期${['日','一','二','三','四','五','六'][tw.getDay()]}）`;
        document.getElementById('live-time').innerText = `${String(tw.getHours()).padStart(2,'0')}:${String(tw.getMinutes()).padStart(2,'0')}:${String(tw.getSeconds()).padStart(2,'0')}`;
      }
      updateClock(); setInterval(updateClock, 1000);
    </script>
    """, height=195)

def render_live_inline_banner(name, role):
    components.html(f"""
    <div style="background:#d4edda; color:#155724; border:1px solid #c3e6cb; border-radius:10px; padding:14px 18px; font-size:22px; font-weight:700; font-family: -apple-system, 'Microsoft JhengHei', sans-serif;">
        👋 {name}（{role}） ｜ <span id="inline-clock">--/-- --:--:-- (星期-)</span>
    </div>
    <script>
      function updateInlineClock() {{
        const tw = new Date(new Date().toLocaleString("en-US", {{ timeZone: "Asia/Taipei" }}));
        document.getElementById('inline-clock').innerText = `${{String(tw.getMonth()+1).padStart(2,'0')}}/${{String(tw.getDate()).padStart(2,'0')}} ${{String(tw.getHours()).padStart(2,'0')}}:${{String(tw.getMinutes()).padStart(2,'0')}}:${{String(tw.getSeconds()).padStart(2,'0')}} (星期${{['日','一','二','三','四','五','六'][tw.getDay()]}})`;
      }}
      updateInlineClock(); setInterval(updateInlineClock, 1000);
    </script>
    """, height=68)

def load_teachers_list(user):
    if st.session_state.teachers_cache is None:
        with st.spinner("讀取導師清單中..."):
            try:
                t_res = api_post({"action": "admin_get_teachers", "admin_username": user["username"], "admin_password": st.session_state.admin_pwd_cache}, timeout=20).json()
                st.session_state.teachers_cache = t_res.get("teachers", []) if t_res.get("status") == "success" else []
            except Exception:
                st.session_state.teachers_cache = []
    return st.session_state.teachers_cache or []

st.markdown('<div class="school-title">🏫 臺中市立大甲高級中等學校</div>', unsafe_allow_html=True)
st.markdown('<div class="school-subtitle">電子巡堂紀錄系統</div>', unsafe_allow_html=True)

# 階段 1：首頁
if not st.session_state.started and st.session_state.user is None:
    if st.session_state.idle_logged_out:
        st.warning(f"⏰ 您已閒置超過 {st.session_state.idle_timeout_minutes} 分鐘，系統已自動儲存草稿並安全登出。")
        st.session_state.idle_logged_out = False
    render_live_hero_clock()
    st.markdown('<div class="start-btn">', unsafe_allow_html=True)
    if st.button("🚀 開始巡堂", use_container_width=True, type="primary"):
        st.session_state.started = True
        st.rerun()
    st.markdown('</div>', unsafe_allow_html=True)

# 階段 2：登入畫面
elif st.session_state.started and st.session_state.user is None:
    st.markdown("### 主管登入")
    with st.form("login_form"):
        username = st.text_input("帳號")
        password = st.text_input("密碼", type="password")
        col1, col2 = st.columns(2)
        with col1: submit_login = st.form_submit_button("登入", use_container_width=True, type="primary")
        with col2: cancel_login = st.form_submit_button("返回", use_container_width=True)
        if cancel_login:
            st.session_state.started = False
            st.rerun()
        if submit_login and username and password:
            with st.spinner("驗證中..."):
                try:
                    data = api_post({"action": "login", "username": username, "password": password, "login_time": datetime.now(tw_tz).strftime("%Y-%m-%d %H:%M:%S")}, timeout=20).json()
                    if data.get("status") == "success":
                        st.session_state.user = data["user"]
                        st.session_state.idle_timeout_minutes = int(data.get("idle_timeout_minutes", 10))
                        st.session_state.last_activity_time = time.time()
                        if data["user"].get("is_admin") or data["user"].get("perm_level") != "normal":
                            st.session_state.admin_pwd_cache = password
                        st.session_state.temp_records = data.get("draft", {}) if isinstance(data.get("draft"), dict) else {}
                        st.rerun()
                    else:
                        st.error(format_friendly_error(data.get("message", "登入失敗")))
                except Exception as e:
                    st.error(format_friendly_error(e))

# 階段 3：已登入
elif st.session_state.user is not None:
    user = st.session_state.user
    perm_level = user.get("perm_level", "normal")
    badge = {"super": "👑 最高管理者", "high": "🔑 高權限管理者", "netadmin": "🛠️ 網管", "staff": "📋 教學組組員"}.get(perm_level, "👤 一般使用者")

    st.markdown('<div class="floating-logout-anchor"></div>', unsafe_allow_html=True)
    if st.button("🚪 登出", key="floating_logout"):
        auto_save_draft_if_needed(force=True)
        st.session_state.user = None
        st.session_state.admin_pwd_cache = ""
        st.session_state.started = False
        st.rerun()

    # ==================== 【獨立頁面】💬 LINE 設定與提醒紀錄 ====================
    if page_mode == "💬 LINE 設定與提醒紀錄":
        st.success(f"{badge}：**{user['name']}**（{user['role']}）｜ LINE 獨立設定中心（國定假日自動略過）")
        if st.button("🔄 重新整理 LINE 資料"):
            st.rerun()

        with st.spinner("讀取 LINE 提醒設定與主管班表中..."):
            try:
                res = api_post({
                    "action": "admin_get_line_panel",
                    "admin_username": user["username"],
                    "admin_password": st.session_state.admin_pwd_cache
                }, timeout=20).json()
            except Exception as e:
                st.error(format_friendly_error(e))
                res = None

        if res and res.get("status") == "success":
            ls = res.get("line_settings", {})
            managers = res.get("managers", [])
            schedule = res.get("schedule", {})
            captured = res.get("captured_users", [])
            logs = res.get("logs", [])

            tab_rule, tab_sched, tab_mgr, tab_push, tab_log = st.tabs([
                "⏰ 提醒時間與假日", "📅 週一～週五主管班表", "👥 多位主管名單", "📢 手動立即推播", "📜 提醒發送紀錄"
            ])

            with tab_rule:
                st.info("✅ **已內建台灣國定假日（2026～2027）**：週末與國定假日一律不發送提醒！\n\n💡 **提醒時間已修復 `1899-12-30` 問題**，儲存時會強制以純文字格式寫入 Google 試算表。")
                with st.form("line_settings_form"):
                    en = st.toggle("啟用自動 LINE 巡堂提醒（總開關）", value=bool(ls.get("line_alert_enabled", True)))
                    c1, c2 = st.columns(2)
                    with c1:
                        m_time = st.text_input("上午檢查時間（HH:MM，24小時制）", value=ls.get("line_morning_check_time", "11:30"))
                    with c2:
                        a_time = st.text_input("下午檢查時間（HH:MM，24小時制）", value=ls.get("line_afternoon_check_time", "16:30"))
                    holidays = st.text_area("額外排除日期（校慶補假、停課日，格式 YYYY-MM-DD，用逗號或換行分隔）", value=ls.get("line_skip_holidays", ""))
                    m_msg = st.text_area("上午未巡堂提醒訊息", value=ls.get("line_morning_msg", ""))
                    a_msg = st.text_area("下午未巡堂提醒訊息", value=ls.get("line_afternoon_msg", ""))
                    if st.form_submit_button("💾 儲存提醒設定", type="primary", use_container_width=True):
                        save_res = api_post({
                            "action": "admin_save_line_settings",
                            "admin_username": user["username"],
                            "admin_password": st.session_state.admin_pwd_cache,
                            "line_settings": {
                                "line_alert_enabled": en,
                                "line_morning_check_time": m_time,
                                "line_afternoon_check_time": a_time,
                                "line_skip_holidays": holidays,
                                "line_morning_msg": m_msg,
                                "line_afternoon_msg": a_msg
                            }
                        }, timeout=20).json()
                        if save_res.get("status") == "success":
                            st.success(save_res.get("message"))
                        else:
                            st.error(save_res.get("message"))

            with tab_sched:
                if not managers:
                    st.warning("請先到「👥 多位主管名單」新增至少一位主管，再來安排週一～週五班表。")
                else:
                    render_drag_and_drop_schedule_preview(managers, schedule)
                    st.divider()
                    st.markdown("#### 雲端班表儲存設定（若某時段未勾選任何人，則預設提醒所有啟用的主管）")
                    mgr_opts = {f"{m['name']} ({m.get('role','')})": m["user_id"] for m in managers}
                    id_to_label = {v: k for k, v in mgr_opts.items()}
                    days = [("mon", "週一"), ("tue", "週二"), ("wed", "週三"), ("thu", "週四"), ("fri", "週五")]
                    new_sched = {}
                    with st.form("line_schedule_form"):
                        for d_key, d_label in days:
                            sc1, sc2 = st.columns(2)
                            with sc1:
                                k_am = f"{d_key}_am"
                                def_am = [id_to_label[u] for u in schedule.get(k_am, []) if u in id_to_label]
                                sel_am = st.multiselect(f"{d_label} 上午", list(mgr_opts.keys()), default=def_am, key=f"ms_{k_am}")
                                new_sched[k_am] = [mgr_opts[x] for x in sel_am]
                            with sc2:
                                k_pm = f"{d_key}_pm"
                                def_pm = [id_to_label[u] for u in schedule.get(k_pm, []) if u in id_to_label]
                                sel_pm = st.multiselect(f"{d_label} 下午", list(mgr_opts.keys()), default=def_pm, key=f"ms_{k_pm}")
                                new_sched[k_pm] = [mgr_opts[x] for x in sel_pm]
                        if st.form_submit_button("💾 儲存週一～週五班表到雲端", type="primary", use_container_width=True):
                            sr = api_post({
                                "action": "admin_save_line_schedule",
                                "admin_username": user["username"],
                                "admin_password": st.session_state.admin_pwd_cache,
                                "schedule": new_sched
                            }, timeout=20).json()
                            if sr.get("status") == "success":
                                st.success(sr.get("message"))
                                st.rerun()
                            else:
                                st.error(sr.get("message"))

            with tab_mgr:
                st.subheader("目前已綁定主管")
                if managers:
                    for m in managers:
                        with st.expander(f"{'🟢' if m['enabled'] else '⚪'} {m['name']}（{m['role'] or '主管'}）— {m['user_id'][:10]}..."):
                            st.write(f"**User ID：** `{m['user_id']}`")
                            if st.button(f"🗑️ 移除 {m['name']}", key=f"del_lm_{m['user_id']}"):
                                dr = api_post({
                                    "action": "admin_delete_line_manager",
                                    "admin_username": user["username"],
                                    "admin_password": st.session_state.admin_pwd_cache,
                                    "user_id": m["user_id"]
                                }, timeout=20).json()
                                if dr.get("status") == "success":
                                    st.success(dr.get("message"))
                                else:
                                    st.error(dr.get("message"))
                                st.rerun()
                else:
                    st.info("目前尚未綁定任何主管，請在下方新增。")

                st.divider()
                st.subheader("➕ 新增 / 更新主管綁定")
                if captured:
                    st.caption("💡 從官方帳號 Webhook 最近抓到的 User ID：")
                    st.dataframe(captured, use_container_width=True)

                with st.form("add_line_manager_form"):
                    mc1, mc2 = st.columns(2)
                    with mc1:
                        m_name = st.text_input("主管姓名")
                        m_role = st.text_input("職稱")
                    with mc2:
                        m_uid = st.text_input("LINE User ID（U開頭33碼）")
                        m_en = st.checkbox("開啟自動巡堂提醒", value=True)
                    m_note = st.text_input("備註（選填）")
                    if st.form_submit_button("💾 儲存主管綁定", type="primary", use_container_width=True):
                        sr = api_post({
                            "action": "admin_save_line_manager",
                            "admin_username": user["username"],
                            "admin_password": st.session_state.admin_pwd_cache,
                            "manager": {"name": m_name, "role": m_role, "user_id": m_uid, "enabled": m_en, "note": m_note}
                        }, timeout=20).json()
                        if sr.get("status") == "success":
                            st.success(sr.get("message"))
                            st.rerun()
                        else:
                            st.error(sr.get("message"))

            with tab_push:
                if not managers:
                    st.warning("請先新增主管。")
                else:
                    opts = {f"{m['name']} ({m['role'] or '主管'})": m["user_id"] for m in managers}
                    selected_labels = st.multiselect("選擇接收主管", list(opts.keys()), default=list(opts.keys()))
                    push_msg = st.text_area("訊息內容", value="🔔 【電子巡堂系統測試】您的 LINE 提醒已成功連線！")
                    if st.button("🚀 立即發送推播", type="primary", use_container_width=True):
                        pr = api_post({
                            "action": "admin_send_line_now",
                            "admin_username": user["username"],
                            "admin_password": st.session_state.admin_pwd_cache,
                            "target_ids": [opts[k] for k in selected_labels],
                            "message_text": push_msg
                        }, timeout=30).json()
                        if pr.get("status") == "success":
                            st.success(pr.get("message"))
                        else:
                            st.error(pr.get("message"))

            with tab_log:
                if logs:
                    st.dataframe(logs, use_container_width=True)
                else:
                    st.info("目前尚無任何 LINE 提醒發送紀錄。")
        elif res:
            st.error(res.get("message", "讀取 LINE 管理資料失敗"))

    # 🛠️ 系統管理後台（已與 LINE 分開）
    elif page_mode == "🛠️ 系統管理後台":
        st.success(f"{badge}：**{user['name']}**（{user['role']}）｜ 系統管理後台")
        if st.button("🔄 重新整理後台資料"):
            st.session_state.teachers_cache = None
            st.rerun()

        try:
            admin_data = api_post({"action": "admin_get_data", "admin_username": user["username"], "admin_password": st.session_state.admin_pwd_cache}, timeout=20).json()
        except Exception as e:
            st.error(format_friendly_error(e))
            admin_data = None

        if admin_data and admin_data.get("status") == "success":
            s = admin_data["settings"]
            st.markdown("### 1. 寄信與通知核心設定")
            with st.form("admin_settings_form"):
                random_delay = st.toggle("啟用導師信件隨機延遲寄送", value=s.get("random_delay_enabled", True))
                col_d1, col_d2 = st.columns(2)
                with col_d1: min_min = st.number_input("延遲最小分鐘數", min_value=0, max_value=120, value=int(s.get("delay_min_minutes", 0)))
                with col_d2: max_min = st.number_input("延遲最大分鐘數", min_value=0, max_value=180, value=int(s.get("delay_max_minutes", 30)))
                send_thanks = st.toggle("正常無狀況班級也寄送「巡堂感謝信」", value=s.get("send_normal_thanks", True))
                idle_min = st.number_input("閒置自動登出時間（分鐘）", min_value=1, max_value=120, value=int(s.get("idle_timeout_minutes", 10)))
                leader_mail = st.text_input("教學組長收件信箱", value=s.get("leader_email", ""))
                if st.form_submit_button("💾 儲存並套用設定", type="primary", use_container_width=True):
                    upd_res = api_post({
                        "action": "admin_update_settings",
                        "admin_username": user["username"],
                        "admin_password": st.session_state.admin_pwd_cache,
                        "settings": {"random_delay_enabled": random_delay, "delay_min_minutes": min_min, "delay_max_minutes": max_min, "send_normal_thanks": send_thanks, "idle_timeout_minutes": idle_min, "leader_email": leader_mail}
                    }, timeout=20).json()
                    if upd_res.get("status") == "success":
                        st.session_state.idle_timeout_minutes = idle_min
                        st.success(upd_res.get("message"))
                        st.rerun()
                    else:
                        st.error(upd_res.get("message"))

            st.divider()
            pending = admin_data.get("pending_mails", [])
            st.markdown(f"### 2. 待寄信件佇列（目前共 {len(pending)} 封）")
            if pending:
                for pm in pending:
                    st.write(f"• **{pm['to']}** ｜ {pm['subject']}（預計：`{pm['scheduled_time']}`）")
                if st.button("⚡ 立即寄出全部待寄信件", type="primary"):
                    fl_res = api_post({"action": "admin_flush_queue", "admin_username": user["username"], "admin_password": st.session_state.admin_pwd_cache}, timeout=30).json()
                    if fl_res.get("status") == "success": st.success(fl_res.get("message")); st.rerun()
                    else: st.error(fl_res.get("message"))
            else:
                st.info("目前沒有排隊等待中的信件。")

    # 🛡️ 權限管理（已拆出 line_panel 獨立開關）
    elif page_mode == "🛡️ 權限管理":
        st.success(f"{badge}：**{user['name']}**（{user['role']}）｜ 權限層級與開關管理")
        try:
            p_res = api_post({"action": "super_get_role_permissions", "admin_username": user["username"], "admin_password": st.session_state.admin_pwd_cache}, timeout=20).json()
        except Exception as e:
            st.error(format_friendly_error(e)); p_res = None
        if p_res and p_res.get("status") == "success":
            perms = p_res["permissions"]
            with st.form("role_perm_matrix_form"):
                h_p = perms.get("high", {})
                st.markdown("### 第二層：高權限")
                h_panel = st.toggle("開啟「系統管理後台」", value=bool(h_p.get("admin_panel", True)), key="h_panel")
                h_line = st.toggle("開啟「LINE 設定與提醒紀錄」", value=bool(h_p.get("line_panel", True)), key="h_line")
                h_tpl = st.toggle("開啟「編修導師訊息文字」", value=bool(h_p.get("edit_templates", False)), key="h_tpl")
                h_tchr = st.toggle("開啟「編修導師資料」", value=bool(h_p.get("edit_teachers", True)), key="h_tchr")
                h_add = st.toggle("開啟「新增帳號」", value=bool(h_p.get("add_user", True)), key="h_add")
                h_sec = st.toggle("開啟「資安與稽核管理」", value=bool(h_p.get("security_audit", False)), key="h_sec")

                st.divider()
                n_p = perms.get("netadmin", {})
                st.markdown("### 第三層：網管")
                n_panel = st.toggle("開啟「系統管理後台」", value=bool(n_p.get("admin_panel", True)), key="n_panel")
                n_line = st.toggle("開啟「LINE 設定與提醒紀錄」", value=bool(n_p.get("line_panel", True)), key="n_line")
                n_tpl = st.toggle("開啟「編修導師訊息文字」", value=bool(n_p.get("edit_templates", False)), key="n_tpl")
                n_tchr = st.toggle("開啟「編修導師資料」", value=bool(n_p.get("edit_teachers", True)), key="n_tchr")
                n_add = st.toggle("開啟「新增帳號」", value=bool(n_p.get("add_user", False)), key="n_add")
                n_sec = st.toggle("開啟「資安與稽核管理」", value=bool(n_p.get("security_audit", True)), key="n_sec")

                if st.form_submit_button("💾 儲存權限開關設定", type="primary", use_container_width=True):
                    save_res = api_post({
                        "action": "super_save_role_permissions",
                        "admin_username": user["username"],
                        "admin_password": st.session_state.admin_pwd_cache,
                        "permissions": {
                            "high": {"admin_panel": h_panel, "line_panel": h_line, "edit_templates": h_tpl, "edit_teachers": h_tchr, "add_user": h_add, "security_audit": h_sec},
                            "netadmin": {"admin_panel": n_panel, "line_panel": n_line, "edit_templates": n_tpl, "edit_teachers": n_tchr, "add_user": n_add, "security_audit": n_sec}
                        }
                    }, timeout=20).json()
                    if save_res.get("status") == "success": st.success(save_res.get("message"))
                    else: st.error(save_res.get("message"))

    # 📝 電子巡堂作業
    else:
        auto_save_draft_if_needed()
        render_live_inline_banner(user["name"], user["role"])
        st.caption(f"☁️ 雲端草稿自動儲存：**{st.session_state.last_save_label}** ｜ 閒置 {st.session_state.idle_timeout_minutes} 分鐘將自動登出")

        nav1, nav2 = st.columns(2)
        with nav1:
            if st.button("📝 步驟一：巡堂填寫", use_container_width=True, type="primary" if st.session_state.patrol_step == "fill" else "secondary"):
                st.session_state.patrol_step = "fill"; st.rerun()
        with nav2:
            if st.button(f"📋 步驟二：確認並送出 ({len(st.session_state.temp_records)} 筆)", use_container_width=True, type="primary" if st.session_state.patrol_step == "review" else "secondary"):
                st.session_state.patrol_step = "review"; st.rerun()

        st.divider()
        sorted_items = sorted(st.session_state.temp_records.items(), key=lambda x: class_sort_key(x[0]))

        if st.session_state.patrol_step == "fill":
            period = st.selectbox("選擇節次", PERIOD_OPTIONS, key="form_period")
            loc_type = st.radio("巡堂地點類型（擇一）", ["🏫 班級", "🏢 教學區"], horizontal=True, key="form_loc_type")
            if loc_type == "🏫 班級":
                c1, c2 = st.columns(2)
                with c1: grade = st.selectbox("年級", [1, 2, 3], format_func=lambda x: f"{x} 年級", key="form_grade")
                with c2: class_num = st.selectbox("班級", list(range(1, 15)), format_func=lambda x: f"{x} 班", key="form_class")
                location = f"{grade}年{class_num}班"
            else:
                area_input = st.text_input("教學區名稱（選填，留空則自動帶入「教學區」）", key="form_area")
                location = area_input.strip() if area_input.strip() else "教學區"

            status_choice = st.radio("巡堂狀況", ["✅ 正常無狀況", "⚠️ 有異常狀況"], horizontal=True, key="form_status")
            is_abnormal = (status_choice == "⚠️ 有異常狀況")
            issues_selected, note, photo_b64 = [], "", ""
            if is_abnormal:
                col_a, col_b = st.columns(2)
                for idx, issue in enumerate(ISSUE_OPTIONS):
                    with (col_a if idx < 3 else col_b):
                        if st.checkbox(issue, key=f"chk_{issue}"): issues_selected.append(issue)
                other_issue = st.text_input("其他狀況補充（選填）", key="form_other")
                if other_issue.strip(): issues_selected.append(other_issue.strip())
                note = st.text_area("會辦處理狀況 / 備註（選填）", key="form_note")
                cam_file = st.camera_input("開啟相機拍攝現場狀況", key=f"cam_{st.session_state.photo_widget_key}")
                if cam_file: photo_b64 = compress_image_to_base64(cam_file)

            if st.button("➕ 加入 / 更新至暫存紀錄", use_container_width=True, type="primary"):
                if is_abnormal and not issues_selected:
                    st.warning("請至少勾選或填寫一項異常狀況！")
                else:
                    st.session_state.temp_records[location] = {
                        "period": period, "location": location,
                        "status": "有異常狀況" if is_abnormal else "正常無狀況",
                        "details": "、".join(issues_selected) if is_abnormal else "正常無狀況",
                        "note": note if is_abnormal else "", "photo_b64": photo_b64 if is_abnormal else ""
                    }
                    auto_save_draft_if_needed(force=True)
                    st.toast(f"已暫存 {location}", icon="✅")
                    st.rerun()
        else:
            if not sorted_items:
                st.info("目前尚未暫存任何紀錄。")
            else:
                for loc, rec in sorted_items:
                    st.markdown(f"{'⚠️' if rec['status']=='有異常狀況' else '✅'} **{rec['location']}**（{rec['period']}）｜ {rec['details']}")
                confirm_send = st.checkbox("我已巡堂完畢，確認以上紀錄皆無誤，準備正式送出")
                if st.button("🚀 結束巡堂並一次送出全部紀錄", use_container_width=True, type="primary", disabled=not confirm_send):
                    submit_now = datetime.now(tw_tz)
                    res = api_post({
                        "action": "submit_batch", "username": user["username"],
                        "timestamp": submit_now.strftime("%Y-%m-%d %H:%M:%S"),
                        "month": str(submit_now.month), "day": str(submit_now.day),
                        "weekday": weekday_map[submit_now.weekday()],
                        "inspector": user["name"], "role": user["role"],
                        "records": [rec for _, rec in sorted_items]
                    }, timeout=60).json()
                    if res.get("status") == "success":
                        st.success(res.get("message"))
                        st.session_state.temp_records = {}
                        if res.get("pdf_url"): st.markdown(f"### 🖨️ [點此開啟並直接列印 PDF]({res['pdf_url']})")
                        if res.get("word_url"): st.markdown(f"### 📝 [點此下載 Word 檔 (.docx)]({res['word_url']})")
                    else:
                        st.error(format_friendly_error(res.get("message", "送出失敗")))

st.markdown('<div class="footer-credit">創作者：余鼎元 丨 AI輔助生成</div>', unsafe_allow_html=True)
