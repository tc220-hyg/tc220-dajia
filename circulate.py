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

# ===== 請填入您在 Google Apps Script「最新部署」後的網址（必須是 /exec 結尾） =====
APPS_SCRIPT_URL = "https://script.google.com/macros/s/AKfycbzzofAYsZwvezrOjp2LIJ57vDvNW_ddU8FY2gyNjlEE7LbeErQUbE9COPLtwbrDwg8UZg/exec"
# ==============================================================================

IDLE_TIMEOUT_SECONDS = 600  # 閒置 10 分鐘自動登出

st.set_page_config(page_title="大甲高中電子巡堂系統", page_icon="🏫", layout="wide")

def compress_image_to_base64(uploaded_file, max_width=1024, quality=75):
    if uploaded_file is None:
        return ""
    try:
        img = Image.open(uploaded_file)
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGB")
        w, h = img.size
        if w > max_width:
            new_h = int(h * (max_width / w))
            img = img.resize((max_width, new_h), Image.Resampling.LANCZOS)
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
    if "UrlFetchApp" in msg or "external_request" in msg:
        return (
            "⚠️ **後端版本過舊或權限未更新**：\n"
            "目前 `circulate.py` 呼叫的網址還在執行舊版包含 `UrlFetchApp` 的程式碼！\n"
            "👉 請確認 Apps Script 已重新「部署 → 管理部署作業 → 編輯 → **建立新版本** → 部署」。"
        )
    elif "OUTPUT_FOLDER_ID" in msg or "folder" in msg.lower():
        return "⚠️ **找不到雲端硬碟資料夾**：請檢查 Apps Script 最上方的 `OUTPUT_FOLDER_ID`。"
    elif "MailApp" in msg or "send_mail" in msg:
        return "⚠️ **寄信權限或額度問題**：請確認教學組長或導師信箱格式正確。"
    elif "Users" in msg:
        return "⚠️ **找不到 Users 工作表**：請確認試算表分頁名稱。"
    elif "Logs" in msg:
        return "⚠️ **找不到 Logs 工作表**：請確認試算表分頁名稱。"
    return f"⚠️ **系統訊息**：{msg}"

def class_sort_key(loc):
    m = re.match(r"(\d+)年(\d+)班", str(loc))
    if m:
        return (0, int(m.group(1)), int(m.group(2)), "")
    return (1, 999, 999, str(loc))

def get_greeting_by_time(dt):
    h = dt.hour
    if 5 <= h < 12:
        return "早安", "美好的一天，感謝您守護校園安全，巡堂辛苦了！"
    elif 12 <= h < 18:
        return "午安", "下午巡堂留意補充水分，感謝您的用心與付出！"
    else:
        return "晚安", "天色已晚，巡堂請注意腳步與安全，辛苦您了！"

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
    if mins < 8 * 60 + 10:
        return "早自習"
    elif 8 * 60 + 10 <= mins < 9 * 60:
        return "第1節"
    elif 9 * 60 <= mins < 9 * 60 + 10:
        return "下課休息"
    elif 9 * 60 + 10 <= mins < 10 * 60:
        return "第2節"
    elif 10 * 60 <= mins < 10 * 60 + 10:
        return "下課休息"
    elif 10 * 60 + 10 <= mins < 11 * 60:
        return "第3節"
    elif 11 * 60 <= mins < 11 * 60 + 10:
        return "下課休息"
    elif 11 * 60 + 10 <= mins < 12 * 60:
        return "第4節"
    elif 12 * 60 <= mins < 13 * 60 + 5:
        return "午休"
    elif 13 * 60 + 5 <= mins < 13 * 60 + 55:
        return "第5節"
    elif 13 * 60 + 55 <= mins < 14 * 60 + 10:
        return "打掃時間"
    elif 14 * 60 + 10 <= mins < 15 * 60:
        return "第6節"
    elif 15 * 60 <= mins < 15 * 60 + 10:
        return "下課休息"
    elif 15 * 60 + 10 <= mins < 16 * 60:
        return "第7節"
    elif 16 * 60 <= mins < 16 * 60 + 10:
        return "下課休息"
    elif 16 * 60 + 10 <= mins < 17 * 60:
        return "第8節"
    else:
        return "放學後"

defaults = {
    "started": False,
    "user": None,
    "admin_pwd_cache": "",
    "show_welcome": False,
    "patrol_step": "fill",
    "submit_done": False,
    "last_submit_result": None,
    "temp_records": {},
    "pending_edit": None,
    "reset_form_after_add": False,
    "period_initialized": False,
    "teachers_cache": None,
    "last_saved_json": "{}",
    "last_save_time": None,
    "last_save_label": "尚未儲存",
    "last_activity_time": None,
    "idle_logged_out": False,
    "form_period": get_default_period(now),
    "form_loc_type": "🏫 班級",
    "form_grade": 1,
    "form_class": 1,
    "form_area": "",
    "form_status": "✅ 正常無狀況",
    "form_issues": [],
    "form_other": "",
    "form_note": "",
    "photo_widget_key": 0,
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
            res = requests.post(APPS_SCRIPT_URL, json={
                "action": "save_draft",
                "username": st.session_state.user["username"],
                "records": clean_records
            }, timeout=8)
            if res.status_code == 200 and "application/json" in res.headers.get("Content-Type", ""):
                data = res.json()
                if data.get("status") == "success":
                    st.session_state.last_saved_json = current_json
                    st.session_state.last_save_time = now_ts
                    st.session_state.last_save_label = datetime.now(tw_tz).strftime("%H:%M:%S")
        except Exception:
            pass

# ===== 閒置 10 分鐘自動登出檢查 =====
if st.session_state.user is not None:
    now_ts = time.time()
    if st.session_state.last_activity_time is not None and (now_ts - st.session_state.last_activity_time > IDLE_TIMEOUT_SECONDS):
        auto_save_draft_if_needed(force=True)
        st.session_state.user = None
        st.session_state.admin_pwd_cache = ""
        st.session_state.started = False
        st.session_state.temp_records = {}
        st.session_state.teachers_cache = None
        st.session_state.patrol_step = "fill"
        st.session_state.submit_done = False
        st.session_state.last_submit_result = None
        st.session_state.period_initialized = False
        st.session_state.last_activity_time = None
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
        if features.get("admin_panel"):
            menu_items.append("🛠️ 系統管理後台")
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
            level_label_map = {
                "super": "👑 最高權限選單",
                "high": "🔑 高權限選單",
                "netadmin": "🛠️ 網管選單",
                "staff": "📋 教學組選單"
            }
            st.markdown(f"### {level_label_map.get(perm_level, '📌 功能選單')}")
            page_mode = st.radio("切換頁面", menu_items, label_visibility="collapsed")

st.markdown(f"""
<style>
.block-container {{
    max-width: 1120px !important;
    padding-top: 4.5rem !important;
    padding-left: 2rem !important;
    padding-right: 2rem !important;
}}
.school-title {{
    font-size: clamp(24px, 3.4vw, 42px) !important;
    font-weight: 900 !important;
    white-space: nowrap !important;
    margin: 0 0 6px 0 !important;
    line-height: 1.3 !important;
}}
.school-subtitle {{
    font-size: clamp(20px, 2.2vw, 28px) !important;
    font-weight: 700 !important;
    color: #4a5568 !important;
    margin: 0 0 18px 0 !important;
}}
html, body, p, li, div[data-testid="stMarkdownContainer"] p {{
    font-size: {base_font_size}px !important;
    line-height: 1.6 !important;
}}
label, .stSelectbox label, .stTextInput label, .stTextArea label {{
    font-size: {base_font_size}px !important;
    font-weight: 700 !important;
}}
div[data-testid="stRadio"] label p,
div[data-testid="stCheckbox"] label p {{
    font-size: {base_font_size + 2}px !important;
    font-weight: 700 !important;
    line-height: 1.6 !important;
}}
div[data-testid="stCheckbox"] input,
div[data-testid="stRadio"] input {{
    transform: scale(1.45);
    margin-right: 12px;
}}
.stButton > button {{
    font-size: {base_font_size}px !important;
    font-weight: 700 !important;
    padding: 0.7rem 1rem !important;
    border-radius: 12px !important;
}}
.stSelectbox div[data-baseweb="select"] > div,
.stTextInput input, .stTextArea textarea {{
    font-size: {base_font_size}px !important;
}}
.start-btn button {{
    font-size: 36px !important;
    padding: 1.3rem 1.5rem !important;
    border-radius: 18px !important;
    font-weight: 900 !important;
}}
.footer-credit {{
    text-align: center;
    color: #718096;
    font-size: 16px !important;
    margin-top: 36px;
    padding-top: 14px;
    border-top: 1px solid #e2e8f0;
}}
.floating-logout-anchor + div[data-testid="stButton"] {{
    position: fixed !important;
    top: 56px !important;
    right: 24px !important;
    z-index: 99999 !important;
    width: auto !important;
}}
.floating-logout-anchor + div[data-testid="stButton"] > button {{
    background-color: #ffffff !important;
    color: #c53030 !important;
    border: 2px solid #c53030 !important;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.15) !important;
    padding: 0.4rem 1.1rem !important;
    border-radius: 999px !important;
    font-size: 18px !important;
    font-weight: 800 !important;
    white-space: nowrap !important;
}}
.floating-logout-anchor + div[data-testid="stButton"] > button:hover {{
    background-color: #fff5f5 !important;
    border-color: #9b2c2c !important;
}}
@keyframes welcomeFadeStayOut {{
    0%   {{ opacity: 0; transform: translate(-50%, -45%) scale(0.95); }}
    10%  {{ opacity: 1; transform: translate(-50%, -50%) scale(1); }}
    85%  {{ opacity: 1; transform: translate(-50%, -50%) scale(1); }}
    100% {{ opacity: 0; transform: translate(-50%, -52%) scale(0.98); visibility: hidden; pointer-events: none; }}
}}
.welcome-center-modal {{
    position: fixed;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%);
    z-index: 100000;
    background: linear-gradient(135deg, #1a365d 0%, #2b6cb0 100%);
    color: #ffffff;
    padding: 36px 48px;
    border-radius: 24px;
    box-shadow: 0 20px 60px rgba(0, 0, 0, 0.35);
    text-align: center;
    min-width: 320px;
    max-width: 88vw;
    animation: welcomeFadeStayOut 3.2s ease-in-out forwards;
    pointer-events: none;
}}
</style>
""", unsafe_allow_html=True)

def render_live_hero_clock():
    components.html("""
    <div style="text-align:center; background:#eef4ff; border:3px solid #2b6cb0; border-radius:20px; padding:32px 16px; margin:8px 0; font-family: -apple-system, BlinkMacSystemFont, 'Microsoft JhengHei', sans-serif;">
        <div id="live-date" style="font-size:28px; color:#2c5282; font-weight:700; margin-bottom:10px;">載入中...</div>
        <div id="live-time" style="font-size:68px; color:#1a365d; font-weight:900; letter-spacing:3px; line-height:1.1;">--:--:--</div>
    </div>
    <script>
      function updateClock() {
        const now = new Date();
        const tw = new Date(now.toLocaleString("en-US", { timeZone: "Asia/Taipei" }));
        const y = tw.getFullYear();
        const m = String(tw.getMonth() + 1).padStart(2, '0');
        const d = String(tw.getDate()).padStart(2, '0');
        const wk = ['日','一','二','三','四','五','六'][tw.getDay()];
        const hh = String(tw.getHours()).padStart(2, '0');
        const mm = String(tw.getMinutes()).padStart(2, '0');
        const ss = String(tw.getSeconds()).padStart(2, '0');
        document.getElementById('live-date').innerText = `${y} 年 ${m} 月 ${d} 日（星期${wk}）`;
        document.getElementById('live-time').innerText = `${hh}:${mm}:${ss}`;
      }
      updateClock();
      setInterval(updateClock, 1000);
    </script>
    """, height=195)

def render_live_inline_banner(name, role):
    components.html(f"""
    <div style="background:#d4edda; color:#155724; border:1px solid #c3e6cb; border-radius:10px; padding:14px 18px; font-size:22px; font-weight:700; font-family: -apple-system, BlinkMacSystemFont, 'Microsoft JhengHei', sans-serif;">
        👋 {name}（{role}） ｜ <span id="inline-clock">--/-- --:--:-- (星期-)</span>
    </div>
    <script>
      function updateInlineClock() {{
        const now = new Date();
        const tw = new Date(now.toLocaleString("en-US", {{ timeZone: "Asia/Taipei" }}));
        const m = String(tw.getMonth() + 1).padStart(2, '0');
        const d = String(tw.getDate()).padStart(2, '0');
        const wk = ['日','一','二','三','四','五','六'][tw.getDay()];
        const hh = String(tw.getHours()).padStart(2, '0');
        const mm = String(tw.getMinutes()).padStart(2, '0');
        const ss = String(tw.getSeconds()).padStart(2, '0');
        document.getElementById('inline-clock').innerText = `${{m}}/${{d}} ${{hh}}:${{mm}}:${{ss}} (星期${{wk}})`;
      }}
      updateInlineClock();
      setInterval(updateInlineClock, 1000);
    </script>
    """, height=68)

def load_teachers_list(user):
    if st.session_state.teachers_cache is None:
        with st.spinner("讀取導師清單中..."):
            try:
                t_res = requests.post(APPS_SCRIPT_URL, json={
                    "action": "admin_get_teachers",
                    "admin_username": user["username"],
                    "admin_password": st.session_state.admin_pwd_cache
                }, timeout=20).json()
                if t_res.get("status") == "success":
                    st.session_state.teachers_cache = t_res.get("teachers", [])
                else:
                    st.error(t_res.get("message", "無法讀取導師清單"))
                    st.session_state.teachers_cache = []
            except Exception as e:
                st.error(f"讀取失敗：{e}")
                st.session_state.teachers_cache = []
    return st.session_state.teachers_cache or []

st.markdown('<div class="school-title">🏫 臺中市立大甲高級中等學校</div>', unsafe_allow_html=True)
st.markdown('<div class="school-subtitle">電子巡堂紀錄系統</div>', unsafe_allow_html=True)

# 階段 1：首頁
if not st.session_state.started and st.session_state.user is None:
    if st.session_state.idle_logged_out:
        st.warning("⏰ 您已閒置超過 10 分鐘，系統已自動儲存草稿並安全登出。")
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
        with col1:
            submit_login = st.form_submit_button("登入", use_container_width=True, type="primary")
        with col2:
            cancel_login = st.form_submit_button("返回", use_container_width=True)

        if cancel_login:
            st.session_state.started = False
            st.rerun()

        if submit_login:
            if not username or not password:
                st.warning("請輸入帳號與密碼")
            else:
                headers = st.context.headers if hasattr(st, "context") and hasattr(st.context, "headers") else {}
                client_ip = headers.get("X-Forwarded-For", headers.get("X-Real-IP", "未知IP"))
                if "," in client_ip:
                    client_ip = client_ip.split(",")[0].strip()
                device_info = headers.get("User-Agent", "未知裝置")

                with st.spinner("驗證中..."):
                    try:
                        res = requests.post(APPS_SCRIPT_URL, json={
                            "action": "login",
                            "username": username,
                            "password": password,
                            "ip": client_ip,
                            "device": device_info,
                            "login_time": datetime.now(tw_tz).strftime("%Y-%m-%d %H:%M:%S")
                        }, timeout=20)
                        if res.status_code != 200 or "application/json" not in res.headers.get("Content-Type", ""):
                            st.error(f"連線異常！HTTP 狀態碼：{res.status_code}")
                        else:
                            data = res.json()
                            if data.get("status") == "success":
                                st.session_state.user = data["user"]
                                st.session_state.last_activity_time = time.time()
                                if data["user"].get("is_admin") or data["user"].get("perm_level") != "normal":
                                    st.session_state.admin_pwd_cache = password
                                st.session_state.show_welcome = True
                                st.session_state.patrol_step = "fill"
                                st.session_state.submit_done = False
                                st.session_state.last_submit_result = None
                                st.session_state.period_initialized = False
                                st.session_state.teachers_cache = None
                                saved_draft = data.get("draft", {})
                                if isinstance(saved_draft, dict) and len(saved_draft) > 0:
                                    st.session_state.temp_records = saved_draft
                                    st.session_state.last_saved_json = json.dumps(strip_photos_for_draft(saved_draft), ensure_ascii=False, sort_keys=True)
                                    st.session_state.last_save_label = "已從雲端帶回"
                                st.rerun()
                            else:
                                st.error(format_friendly_error(data.get("message", "登入失敗")))
                    except Exception as e:
                        st.error(format_friendly_error(e))

# 階段 3：已登入
elif st.session_state.user is not None:
    user = st.session_state.user
    perm_level = user.get("perm_level", "normal")
    badge_map = {
        "super": "👑 最高管理者",
        "high": "🔑 高權限管理者",
        "netadmin": "🛠️ 網管",
        "staff": "📋 教學組組員"
    }
    badge = badge_map.get(perm_level, "👤 一般使用者")

    if st.session_state.show_welcome:
        greet_word, greet_sub = get_greeting_by_time(datetime.now(tw_tz))
        draft_note = f"<div style='font-size:18px; margin-top:12px; color:#fefcbf;'>💾 已自動帶回您上次未送出的 {len(st.session_state.temp_records)} 筆暫存紀錄</div>" if len(st.session_state.temp_records) > 0 else ""
        st.markdown(f"""
        <div class="welcome-center-modal">
            <div style="font-size:36px; font-weight:900; margin-bottom:10px;">
                {greet_word}，{user['name']} {user['role']}
            </div>
            <div style="font-size:22px; opacity:0.95;">
                {greet_sub}
            </div>
            {draft_note}
        </div>
        """, unsafe_allow_html=True)
        st.session_state.show_welcome = False

    st.markdown('<div class="floating-logout-anchor"></div>', unsafe_allow_html=True)
    if st.button("🚪 登出", key="floating_logout"):
        auto_save_draft_if_needed(force=True)
        st.session_state.user = None
        st.session_state.admin_pwd_cache = ""
        st.session_state.started = False
        st.session_state.temp_records = {}
        st.session_state.teachers_cache = None
        st.session_state.patrol_step = "fill"
        st.session_state.submit_done = False
        st.session_state.last_submit_result = None
        st.session_state.period_initialized = False
        st.session_state.last_activity_time = None
        st.rerun()

    # 🔐 資安與稽核管理
    if page_mode == "🔐 資安與稽核管理":
        st.success(f"{badge}：**{user['name']}**（{user['role']}）｜ 資安與稽核管理")
        if st.button("🔄 重新整理資安與稽核資料"):
            st.rerun()

        with st.spinner("載入帳號鎖定狀態與登入稽核紀錄..."):
            try:
                sec_res = requests.post(APPS_SCRIPT_URL, json={
                    "action": "admin_get_security_data",
                    "admin_username": user["username"],
                    "admin_password": st.session_state.admin_pwd_cache
                }, timeout=20).json()
            except Exception as e:
                st.error(format_friendly_error(e))
                sec_res = None

        if sec_res and sec_res.get("status") == "success":
            locked = sec_res.get("locked_users", [])
            st.markdown("### 1. 帳號錯誤次數與解鎖管理")
            if not locked:
                st.info("目前沒有任何被鎖定或登入錯誤紀錄的帳號。")
            else:
                for lu in locked:
                    col_u1, col_u2 = st.columns([4, 1])
                    with col_u1:
                        status_txt = f"🔒 鎖定中（剩約 {lu['remain_min']} 分）" if lu["is_locked"] else "⚠️ 有錯誤紀錄"
                        st.write(f"帳號：**{lu['username']}** ｜ 累計錯誤 {lu['fail_count']} 次 ｜ {status_txt}")
                    with col_u2:
                        if st.button("解鎖", key=f"unlock_{lu['username']}"):
                            ul_res = requests.post(APPS_SCRIPT_URL, json={
                                "action": "admin_unlock_user",
                                "admin_username": user["username"],
                                "admin_password": st.session_state.admin_pwd_cache,
                                "target_username": lu["username"]
                            }, timeout=20).json()
                            if ul_res.get("status") == "success":
                                st.success(ul_res.get("message"))
                                st.rerun()
                            else:
                                st.error(ul_res.get("message"))
            st.divider()
            logs = sec_res.get("recent_logs", [])
            st.markdown("### 2. 最近 20 筆登入稽核紀錄")
            if logs:
                st.dataframe(logs, use_container_width=True)
            else:
                st.info("尚無登入紀錄。")
        elif sec_res:
            st.error(sec_res.get("message", "載入失敗"))

    # 🛡️ 權限管理
    elif page_mode == "🛡️ 權限管理":
        st.success(f"{badge}：**{user['name']}**（{user['role']}）｜ 權限層級與開關管理")
        tab_perm_toggle, tab_perm_users = st.tabs(["⚙️ 各層級功能開關", "👥 調整帳號權限等級"])

        with tab_perm_toggle:
            with st.spinner("讀取權限開關設定..."):
                try:
                    p_res = requests.post(APPS_SCRIPT_URL, json={
                        "action": "super_get_role_permissions",
                        "admin_username": user["username"],
                        "admin_password": st.session_state.admin_pwd_cache
                    }, timeout=20).json()
                except Exception as e:
                    st.error(format_friendly_error(e))
                    p_res = None

            if p_res and p_res.get("status") == "success":
                perms = p_res["permissions"]
                with st.form("role_perm_matrix_form"):
                    st.markdown("### 第二層：高權限")
                    h_p = perms.get("high", {})
                    h_panel = st.toggle("開啟「系統管理後台」", value=bool(h_p.get("admin_panel", True)), key="h_panel")
                    h_tpl = st.toggle("開啟「編修導師訊息文字」", value=bool(h_p.get("edit_templates", False)), key="h_tpl")
                    h_tchr = st.toggle("開啟「編修導師資料」", value=bool(h_p.get("edit_teachers", True)), key="h_tchr")
                    h_add = st.toggle("開啟「新增帳號（限向下建立）」", value=bool(h_p.get("add_user", True)), key="h_add")
                    h_sec = st.toggle("開啟「資安與稽核管理（解鎖／登入紀錄）」", value=bool(h_p.get("security_audit", False)), key="h_sec")

                    st.divider()
                    st.markdown("### 第三層：網管")
                    n_p = perms.get("netadmin", {})
                    n_panel = st.toggle("開啟「系統管理後台」", value=bool(n_p.get("admin_panel", True)), key="n_panel")
                    n_tpl = st.toggle("開啟「編修導師訊息文字」", value=bool(n_p.get("edit_templates", False)), key="n_tpl")
                    n_tchr = st.toggle("開啟「編修導師資料」", value=bool(n_p.get("edit_teachers", True)), key="n_tchr")
                    n_add = st.toggle("開啟「新增帳號（限一般）」", value=bool(n_p.get("add_user", False)), key="n_add")
                    n_sec = st.toggle("開啟「資安與稽核管理（解鎖／登入紀錄）」", value=bool(n_p.get("security_audit", True)), key="n_sec")

                    st.divider()
                    st.markdown("### 第三層：教學組組員")
                    s_p = perms.get("staff", {})
                    s_panel = st.toggle("開啟「系統管理後台」", value=bool(s_p.get("admin_panel", False)), key="s_panel")
                    s_tpl = st.toggle("開啟「編修導師訊息文字」", value=bool(s_p.get("edit_templates", False)), key="s_tpl")
                    s_tchr = st.toggle("開啟「編修導師資料」", value=bool(s_p.get("edit_teachers", True)), key="s_tchr")
                    s_add = st.toggle("開啟「新增帳號（限一般）」", value=bool(s_p.get("add_user", False)), key="s_add")
                    s_sec = st.toggle("開啟「資安與稽核管理（解鎖／登入紀錄）」", value=bool(s_p.get("security_audit", False)), key="s_sec")

                    if st.form_submit_button("💾 儲存權限開關設定", type="primary", use_container_width=True):
                        save_res = requests.post(APPS_SCRIPT_URL, json={
                            "action": "super_save_role_permissions",
                            "admin_username": user["username"],
                            "admin_password": st.session_state.admin_pwd_cache,
                            "permissions": {
                                "high": {
                                    "admin_panel": h_panel, "edit_templates": h_tpl, "edit_teachers": h_tchr, "add_user": h_add, "security_audit": h_sec
                                },
                                "netadmin": {
                                    "admin_panel": n_panel, "edit_templates": n_tpl, "edit_teachers": n_tchr, "add_user": n_add, "security_audit": n_sec
                                },
                                "staff": {
                                    "admin_panel": s_panel, "edit_templates": s_tpl, "edit_teachers": s_tchr, "add_user": s_add, "security_audit": s_sec
                                }
                            }
                        }, timeout=20).json()
                        if save_res.get("status") == "success":
                            st.success(save_res.get("message"))
                        else:
                            st.error(save_res.get("message"))
            elif p_res:
                st.error(p_res.get("message"))

        with tab_perm_users:
            with st.spinner("讀取使用者清單..."):
                try:
                    u_res = requests.post(APPS_SCRIPT_URL, json={
                        "action": "super_get_users",
                        "admin_username": user["username"],
                        "admin_password": st.session_state.admin_pwd_cache
                    }, timeout=20).json()
                except Exception as e:
                    st.error(format_friendly_error(e))
                    u_res = None

            if u_res and u_res.get("status") == "success":
                all_users = u_res.get("users", [])
                if all_users:
                    st.dataframe(all_users, use_container_width=True)
                    u_map = {f"{u['username']} - {u['name']}（目前：{u['permission']}）": u for u in all_users}
                    chosen_u_label = st.selectbox("選擇要調整權限的帳號", list(u_map.keys()))
                    chosen_u = u_map[chosen_u_label]
                    perm_choices = ["最高管理者", "高權限", "網管", "教學組組員", "一般"]
                    cur_idx = perm_choices.index(chosen_u["permission"]) if chosen_u["permission"] in perm_choices else 4
                    new_perm_val = st.selectbox("設定新權限等級", perm_choices, index=cur_idx)
                    if st.button("💾 更新此帳號權限", type="primary", use_container_width=True):
                        upd_u = requests.post(APPS_SCRIPT_URL, json={
                            "action": "super_update_user_permission",
                            "admin_username": user["username"],
                            "admin_password": st.session_state.admin_pwd_cache,
                            "target_username": chosen_u["username"],
                            "new_permission": new_perm_val
                        }, timeout=20).json()
                        if upd_u.get("status") == "success":
                            st.success(upd_u.get("message"))
                            st.rerun()
                        else:
                            st.error(upd_u.get("message"))
            elif u_res:
                st.error(u_res.get("message"))

    # ➕ 新增帳號
    elif page_mode == "➕ 新增帳號":
        st.success(f"{badge}：**{user['name']}**（{user['role']}）｜ 新增使用者帳號")
        st.markdown("### 建立新帳號（僅能向下指派權限）")
        with st.form("page_add_user_form", clear_on_submit=True):
            new_u = st.text_input("帳號", placeholder="請輸入登入帳號")
            new_p = st.text_input("密碼", type="password", placeholder="請輸入登入密碼")
            new_n = st.text_input("姓名", placeholder="例如：王小明")
            new_r = st.text_input("職稱", placeholder="例如：學務主任、教學組長")

            if perm_level == "super":
                perm_options = ["高權限", "網管", "教學組組員", "一般", "最高管理者"]
            elif perm_level == "high":
                perm_options = ["網管", "教學組組員", "一般"]
            else:
                perm_options = ["一般"]

            new_perm = st.selectbox("權限等級", perm_options)
            submitted = st.form_submit_button("✅ 新增帳號", type="primary", use_container_width=True)
            if submitted:
                if not new_u.strip() or not new_p.strip() or not new_n.strip() or not new_r.strip():
                    st.warning("請完整填寫帳號、密碼、姓名與職稱！")
                else:
                    with st.spinner("新增中..."):
                        try:
                            add_res = requests.post(APPS_SCRIPT_URL, json={
                                "action": "admin_add_user",
                                "admin_username": user["username"],
                                "admin_password": st.session_state.admin_pwd_cache,
                                "new_user": {
                                    "username": new_u.strip(),
                                    "password": new_p.strip(),
                                    "name": new_n.strip(),
                                    "role": new_r.strip(),
                                    "permission": new_perm
                                }
                            }, timeout=20).json()
                            if add_res.get("status") == "success":
                                st.success(add_res.get("message"))
                            else:
                                st.error(add_res.get("message", "新增失敗"))
                        except Exception as e:
                            st.error(f"連線錯誤：{e}")

    # ✉️ 編修導師訊息文字（純文字版，完全無程式碼變數！）
    elif page_mode == "✉️ 編修導師訊息文字":
        st.success(f"{badge}：**{user['name']}**（{user['role']}）｜ 編修導師訊息文字（純文字，免改程式碼）")
        with st.spinner("讀取目前信件文字設定中..."):
            try:
                res = requests.post(APPS_SCRIPT_URL, json={
                    "action": "admin_get_data",
                    "admin_username": user["username"],
                    "admin_password": st.session_state.admin_pwd_cache
                }, timeout=20)
                tpl_data = res.json()
            except Exception as e:
                st.error(format_friendly_error(e))
                tpl_data = None

        if tpl_data and tpl_data.get("status") == "success":
            s = tpl_data["settings"]
            st.info("💡 班級、時間、節次、巡堂狀況、備註與照片連結皆由**系統自動帶入**，您只需要修改下方的純文字即可，不用擔心改壞格式。")
            with st.form("teacher_tpl_form"):
                abnormal_closing = st.text_area("1️⃣ 異常通知信 — 結尾提醒文字", value=s.get("abnormal_closing_text", ""), height=110)
                normal_closing = st.text_area("2️⃣ 正常感謝信 — 內文文字", value=s.get("normal_closing_text", ""), height=110)
                sig_text = st.text_area("3️⃣ 所有信件固定署名", value=s.get("email_signature_text", ""), height=100)

                if st.form_submit_button("💾 儲存訊息文字", type="primary", use_container_width=True):
                    upd_res = requests.post(APPS_SCRIPT_URL, json={
                        "action": "admin_update_settings",
                        "admin_username": user["username"],
                        "admin_password": st.session_state.admin_pwd_cache,
                        "settings": {
                            "abnormal_closing_text": abnormal_closing,
                            "normal_closing_text": normal_closing,
                            "email_signature_text": sig_text
                        }
                    }, timeout=20).json()
                    if upd_res.get("status") == "success":
                        st.success(upd_res.get("message"))
                    else:
                        st.error(upd_res.get("message"))
        elif tpl_data:
            st.error(tpl_data.get("message", "載入設定失敗"))

    # 👩‍🏫 編修導師資料
    elif page_mode == "👩‍🏫 編修導師資料":
        st.success(f"{badge}：**{user['name']}**（{user['role']}）｜ 編修導師資料（班級、姓名、信箱）")
        if st.button("🔄 重新載入導師清單"):
            st.session_state.teachers_cache = None
            st.rerun()

        teachers = load_teachers_list(user)
        existing_classes = {t["class_name"].replace(" ", "") for t in teachers}
        tab_edit, tab_add, tab_list = st.tabs(["✏️ 修改既有導師", "➕ 新增導師", "📋 檢視全部清單"])

        with tab_edit:
            if not teachers:
                st.info("目前尚未有任何導師資料，請先至「➕ 新增導師」建立。")
            else:
                t_map = {f"{t['class_name']} - {t['name']} ({t['email']})": t for t in teachers}
                chosen_label = st.selectbox("請選擇要修改的班級導師", list(t_map.keys()))
                chosen_t = t_map[chosen_label]

                with st.form("edit_teacher_form"):
                    edit_cls = st.text_input("班級", value=chosen_t["class_name"])
                    edit_name = st.text_input("導師姓名", value=chosen_t["name"])
                    edit_email = st.text_input("導師信箱", value=chosen_t["email"])
                    col_s, col_d = st.columns(2)
                    with col_s:
                        save_btn = st.form_submit_button("💾 儲存修改", type="primary", use_container_width=True)
                    with col_d:
                        del_btn = st.form_submit_button("🗑️ 刪除這筆導師", use_container_width=True)

                    if save_btn:
                        if not edit_cls.strip() or not edit_name.strip() or not edit_email.strip():
                            st.warning("請完整填寫班級、姓名與信箱！")
                        else:
                            with st.spinner("更新中..."):
                                r = requests.post(APPS_SCRIPT_URL, json={
                                    "action": "admin_save_teacher",
                                    "admin_username": user["username"],
                                    "admin_password": st.session_state.admin_pwd_cache,
                                    "original_class": chosen_t["class_name"],
                                    "class_name": edit_cls.strip(),
                                    "name": edit_name.strip(),
                                    "email": edit_email.strip()
                                }, timeout=20).json()
                                if r.get("status") == "success":
                                    st.success(r.get("message"))
                                    st.session_state.teachers_cache = None
                                    st.rerun()
                                else:
                                    st.warning(r.get("message"))

                    if del_btn:
                        with st.spinner("刪除中..."):
                            r = requests.post(APPS_SCRIPT_URL, json={
                                "action": "admin_delete_teacher",
                                "admin_username": user["username"],
                                "admin_password": st.session_state.admin_pwd_cache,
                                "class_name": chosen_t["class_name"]
                            }, timeout=20).json()
                            if r.get("status") == "success":
                                st.success(r.get("message"))
                                st.session_state.teachers_cache = None
                                st.rerun()
                            else:
                                st.error(r.get("message"))

        with tab_add:
            col_ag, col_ac = st.columns(2)
            with col_ag:
                add_grade = st.selectbox("選擇年級", [1, 2, 3], format_func=lambda x: f"{x} 年級", key="add_t_grade")
            with col_ac:
                add_class = st.selectbox("選擇班級", list(range(1, 15)), format_func=lambda x: f"{x} 班", key="add_t_class")
            add_cls = f"{add_grade}年{add_class}班"

            if add_cls in existing_classes:
                st.warning(f"⚠️ 提醒：班級「**{add_cls}**」已經在導師清單中！如需修改請切換至「✏️ 修改既有導師」分頁。")
            else:
                st.info(f"準備新增班級：**{add_cls}**")

            with st.form("add_teacher_form", clear_on_submit=True):
                add_name = st.text_input("導師姓名", placeholder="例如：陳大明")
                add_email = st.text_input("導師信箱", placeholder="例如：teacher@djsh.tc.edu.tw")
                if st.form_submit_button("➕ 新增導師資料", type="primary", use_container_width=True):
                    if not add_name.strip() or not add_email.strip():
                        st.warning("請完整填寫導師姓名與信箱！")
                    elif add_cls in existing_classes:
                        st.warning(f"⚠️ 警告：班級「{add_cls}」已存在，不可重複新增！請至「✏️ 修改既有導師」進行修改。")
                    else:
                        with st.spinner("新增中..."):
                            r = requests.post(APPS_SCRIPT_URL, json={
                                "action": "admin_save_teacher",
                                "admin_username": user["username"],
                                "admin_password": st.session_state.admin_pwd_cache,
                                "original_class": "",
                                "class_name": add_cls,
                                "name": add_name.strip(),
                                "email": add_email.strip()
                            }, timeout=20).json()
                            if r.get("status") == "success":
                                st.success(r.get("message"))
                                st.session_state.teachers_cache = None
                                st.rerun()
                            else:
                                st.warning(r.get("message"))

        with tab_list:
            if teachers:
                st.dataframe(teachers, use_container_width=True)
            else:
                st.info("目前沒有導師資料。")

    # 🛠️ 系統管理後台
    elif page_mode == "🛠️ 系統管理後台":
        st.success(f"{badge}：**{user['name']}**（{user['role']}）｜ 系統管理後台")
        if st.button("🔄 重新整理後台資料"):
            st.session_state.teachers_cache = None
            st.rerun()

        with st.spinner("載入系統設定與監控資料中..."):
            try:
                res = requests.post(APPS_SCRIPT_URL, json={
                    "action": "admin_get_data",
                    "admin_username": user["username"],
                    "admin_password": st.session_state.admin_pwd_cache
                }, timeout=20)
                admin_data = res.json()
            except Exception as e:
                st.error(format_friendly_error(e))
                admin_data = None

        if admin_data and admin_data.get("status") == "success":
            s = admin_data["settings"]

            st.markdown("### 1. 寄信與通知核心設定")
            with st.form("admin_settings_form"):
                random_delay = st.toggle("啟用導師信件隨機延遲寄送（關閉則立即寄出）", value=s.get("random_delay_enabled", True))
                col_d1, col_d2 = st.columns(2)
                with col_d1:
                    min_min = st.number_input("延遲最小分鐘數", min_value=0, max_value=120, value=int(s.get("delay_min_minutes", 0)))
                with col_d2:
                    max_min = st.number_input("延遲最大分鐘數", min_value=0, max_value=180, value=int(s.get("delay_max_minutes", 30)))

                send_thanks = st.toggle("正常無狀況班級也寄送「巡堂感謝信」給導師", value=s.get("send_normal_thanks", True))
                leader_mail = st.text_input("教學組長收件信箱", value=s.get("leader_email", ""))

                if st.form_submit_button("💾 儲存並套用設定", type="primary", use_container_width=True):
                    if min_min > max_min:
                        st.warning("最小分鐘數不可大於最大分鐘數！")
                    else:
                        upd_res = requests.post(APPS_SCRIPT_URL, json={
                            "action": "admin_update_settings",
                            "admin_username": user["username"],
                            "admin_password": st.session_state.admin_pwd_cache,
                            "settings": {
                                "random_delay_enabled": random_delay,
                                "delay_min_minutes": min_min,
                                "delay_max_minutes": max_min,
                                "send_normal_thanks": send_thanks,
                                "leader_email": leader_mail
                            }
                        }, timeout=20).json()
                        if upd_res.get("status") == "success":
                            st.success(upd_res.get("message"))
                            st.rerun()
                        else:
                            st.error(upd_res.get("message"))

            st.divider()

            pending = admin_data.get("pending_mails", [])
            st.markdown(f"### 2. 待寄信件佇列（目前共 {len(pending)} 封排隊中）")
            if not pending:
                st.info("目前沒有排隊等待中的信件。")
            else:
                for pm in pending:
                    st.write(f"• **{pm['to']}** ｜ {pm['subject']}（預計：`{pm['scheduled_time']}`）")
                if st.button("⚡ 立即寄出全部待寄信件（不等延遲時間）", type="primary"):
                    with st.spinner("正在強制寄出佇列中所有信件..."):
                        fl_res = requests.post(APPS_SCRIPT_URL, json={
                            "action": "admin_flush_queue",
                            "admin_username": user["username"],
                            "admin_password": st.session_state.admin_pwd_cache
                        }, timeout=30).json()
                        if fl_res.get("status") == "success":
                            st.success(fl_res.get("message"))
                            st.rerun()
                        else:
                            st.error(fl_res.get("message"))

            st.divider()

            st.markdown("### 3. 手動發送訊息給導師（單選／複選）")
            teachers = load_teachers_list(user)
            if teachers:
                t_options = {f"{t['class_name']} - {t['name']}": t["class_name"] for t in teachers}

                send_mode = st.radio("選擇寄送對象模式", ["單選一位導師", "複選多位導師", "全校所有導師"], horizontal=True)
                selected_classes = []

                if send_mode == "單選一位導師":
                    chosen = st.selectbox("請選擇導師", list(t_options.keys()))
                    if chosen:
                        selected_classes = [t_options[chosen]]
                elif send_mode == "複選多位導師":
                    chosen_list = st.multiselect("請勾選多位導師", list(t_options.keys()))
                    selected_classes = [t_options[c] for c in chosen_list]
                else:
                    selected_classes = list(t_options.values())
                    st.info(f"將寄送給全校共 **{len(selected_classes)}** 位導師。")

                msg_subject = st.text_input("信件主旨", placeholder="例如：【教務處通知】今日巡堂補充說明")
                msg_body = st.text_area("信件內容（系統會自動加上稱謂與固定署名）", height=150)

                if st.button("📨 立即發送訊息給導師", type="primary", use_container_width=True):
                    if not selected_classes:
                        st.warning("請至少選擇一位導師！")
                    elif not msg_subject.strip() or not msg_body.strip():
                        st.warning("請填寫信件主旨與內容！")
                    else:
                        with st.spinner("正在發送信件..."):
                            s_res = requests.post(APPS_SCRIPT_URL, json={
                                "action": "admin_send_teacher_message",
                                "admin_username": user["username"],
                                "admin_password": st.session_state.admin_pwd_cache,
                                "target_classes": selected_classes,
                                "subject": msg_subject.strip(),
                                "message_body": msg_body.strip()
                            }, timeout=30).json()
                            if s_res.get("status") == "success":
                                st.success(s_res.get("message"))
                            else:
                                st.error(s_res.get("message"))

        elif admin_data:
            st.error(admin_data.get("message", "載入失敗"))

    # 📝 電子巡堂作業
    else:
        if st.session_state.reset_form_after_add:
            st.session_state.form_status = "✅ 正常無狀況"
            st.session_state.form_issues = []
            st.session_state.form_other = ""
            st.session_state.form_note = ""
            st.session_state.form_area = ""
            st.session_state.photo_widget_key += 1
            for issue in ISSUE_OPTIONS:
                st.session_state[f"chk_{issue}"] = False
            st.session_state.reset_form_after_add = False

        if st.session_state.pending_edit is not None:
            loc, rec = st.session_state.pending_edit
            m = re.match(r"(\d+)年(\d+)班", loc)
            if m:
                st.session_state.form_loc_type = "🏫 班級"
                st.session_state.form_grade = int(m.group(1))
                st.session_state.form_class = int(m.group(2))
                st.session_state.form_area = ""
            else:
                st.session_state.form_loc_type = "🏢 教學區"
                st.session_state.form_area = loc

            st.session_state.form_period = rec["period"] if rec["period"] in PERIOD_OPTIONS else get_default_period(datetime.now(tw_tz))
            if rec["status"] == "有異常狀況":
                st.session_state.form_status = "⚠️ 有異常狀況"
                parts = [p.strip() for p in rec["details"].split("、") if p.strip()]
                st.session_state.form_issues = [p for p in parts if p in ISSUE_OPTIONS]
                for issue in ISSUE_OPTIONS:
                    st.session_state[f"chk_{issue}"] = (issue in st.session_state.form_issues)
                st.session_state.form_other = "、".join([p for p in parts if p not in ISSUE_OPTIONS])
                st.session_state.form_note = rec.get("note", "")
            else:
                st.session_state.form_status = "✅ 正常無狀況"
                st.session_state.form_issues = []
                for issue in ISSUE_OPTIONS:
                    st.session_state[f"chk_{issue}"] = False
                st.session_state.form_other = ""
                st.session_state.form_note = ""
            st.session_state.pending_edit = None
            st.session_state.patrol_step = "fill"
            st.toast(f"已將 {loc} 帶入表單，修改後請按「加入 / 更新」", icon="✏️")

        auto_save_draft_if_needed()

        render_live_inline_banner(user["name"], user["role"])

        st.caption(f"☁️ 雲端草稿自動儲存：**{st.session_state.last_save_label}** ｜ 閒置 10 分鐘將自動登出")

        nav1, nav2 = st.columns(2)
        with nav1:
            if st.button(
                "📝 步驟一：巡堂填寫",
                use_container_width=True,
                type="primary" if st.session_state.patrol_step == "fill" else "secondary"
            ):
                st.session_state.patrol_step = "fill"
                st.session_state.submit_done = False
                st.session_state.last_submit_result = None
                st.rerun()
        with nav2:
            if st.button(
                f"📋 步驟二：確認並送出 ({len(st.session_state.temp_records)} 筆)",
                use_container_width=True,
                type="primary" if st.session_state.patrol_step == "review" else "secondary"
            ):
                st.session_state.patrol_step = "review"
                st.rerun()

        st.divider()

        sorted_items = sorted(st.session_state.temp_records.items(), key=lambda x: class_sort_key(x[0]))

        if st.session_state.patrol_step == "fill":
            st.markdown("### 填寫 / 編修巡堂狀況")
            current_now = datetime.now(tw_tz)
            expected_period = get_default_period(current_now)

            if not st.session_state.period_initialized:
                st.session_state.form_period = expected_period
                st.session_state.period_initialized = True

            period = st.selectbox("選擇節次", PERIOD_OPTIONS, key="form_period")
            if period != expected_period:
                st.warning(
                    f"⚠️ **時段警訊**：目前時間為 **{current_now.strftime('%H:%M')}**，"
                    f"依作息表應為「**{expected_period}**」。您目前選擇的是「**{period}**」，請確認是否無誤！"
                )

            loc_type = st.radio("巡堂地點類型（擇一）", ["🏫 班級", "🏢 教學區"], horizontal=True, key="form_loc_type")

            if loc_type == "🏫 班級":
                c1, c2 = st.columns(2)
                with c1:
                    grade = st.selectbox("年級", [1, 2, 3], format_func=lambda x: f"{x} 年級", key="form_grade")
                with c2:
                    class_num = st.selectbox("班級", list(range(1, 15)), format_func=lambda x: f"{x} 班", key="form_class")
                location = f"{grade}年{class_num}班"
            else:
                area_input = st.text_input("教學區名稱", placeholder="例如：教學區、中興樓二樓走廊、專科教室區", key="form_area")
                location = area_input.strip()

            if location:
                if location in st.session_state.temp_records:
                    st.warning(f"目前選擇：**{location}**（已在暫存清單中，儲存將更新同一列）")
                else:
                    st.info(f"目前選擇：**{location}**")
            else:
                st.info("請先輸入「教學區名稱」")

            status_choice = st.radio("巡堂狀況", ["✅ 正常無狀況", "⚠️ 有異常狀況"], horizontal=True, key="form_status")

            is_abnormal = (status_choice == "⚠️ 有異常狀況")
            issues_selected = []
            note = ""
            photo_b64 = ""

            if is_abnormal:
                st.write("請勾選異常狀況（可複選）：")
                col_a, col_b = st.columns(2)
                for idx, issue in enumerate(ISSUE_OPTIONS):
                    target_col = col_a if idx < 3 else col_b
                    with target_col:
                        checked = st.checkbox(issue, key=f"chk_{issue}")
                        if checked:
                            issues_selected.append(issue)

                other_issue = st.text_input("其他狀況補充（選填）", key="form_other")
                if other_issue.strip():
                    issues_selected.append(other_issue.strip())

                note = st.text_area("會辦處理狀況 / 備註（選填）", placeholder="例如：已提醒任課老師與班長立即改善", key="form_note")

                st.markdown("#### 📷 現場照片紀錄（選填，每筆限 1 張）")
                tab_cam, tab_up = st.tabs(["📸 直接拍照", "🖼️ 從相簿上傳"])
                cam_file = None
                up_file = None
                with tab_cam:
                    cam_file = st.camera_input("開啟相機拍攝現場狀況", key=f"cam_{st.session_state.photo_widget_key}")
                with tab_up:
                    up_file = st.file_uploader("選擇相片檔案 (JPG/PNG)", type=["jpg", "jpeg", "png"], key=f"up_{st.session_state.photo_widget_key}")

                chosen_photo = cam_file if cam_file is not None else up_file
                if chosen_photo is not None:
                    photo_b64 = compress_image_to_base64(chosen_photo)
                    if photo_b64:
                        st.success("✅ 照片已自動壓縮並準備完成，按下下方「加入 / 更新」後將一併保留！")
                elif location and location in st.session_state.temp_records and st.session_state.temp_records[location].get("photo_b64"):
                    photo_b64 = st.session_state.temp_records[location]["photo_b64"]
                    st.info("ℹ️ 此地點目前已暫存 1 張照片（若未重拍／重傳，將保留原照片）。")

            st.markdown("")
            if st.button("➕ 加入 / 更新至暫存紀錄", use_container_width=True, type="primary"):
                if not location:
                    st.warning("請輸入教學區名稱！")
                elif is_abnormal and not issues_selected:
                    st.warning("選擇「有異常狀況」時，請至少勾選或填寫一項狀況！")
                else:
                    is_update = location in st.session_state.temp_records
                    st.session_state.temp_records[location] = {
                        "period": period,
                        "location": location,
                        "status": "有異常狀況" if is_abnormal else "正常無狀況",
                        "details": "、".join(issues_selected) if is_abnormal else "正常無狀況",
                        "note": note if is_abnormal else "",
                        "photo_b64": photo_b64 if is_abnormal else ""
                    }
                    auto_save_draft_if_needed(force=True)
                    st.session_state.reset_form_after_add = True
                    st.session_state.submit_done = False
                    if is_update:
                        st.toast(f"已更新 {location} 的巡堂紀錄", icon="🔄")
                    else:
                        st.toast(f"已暫存 {location}（目前共 {len(st.session_state.temp_records)} 筆）", icon="✅")
                    st.rerun()

            st.divider()
            st.markdown(f"### 📊 目前填寫狀況預覽（已暫存 {len(sorted_items)} 筆）")
            if not sorted_items:
                st.caption("尚未新增任何巡堂紀錄。")
            else:
                for loc, rec in sorted_items:
                    badge_icon = "⚠️" if rec["status"] == "有異常狀況" else "✅"
                    photo_tag = " 📷" if rec.get("photo_b64") else ""
                    st.markdown(f"{badge_icon} **{rec['location']}**（{rec['period']}）｜ {rec['details']}{photo_tag}" + (f" ｜ 備註：{rec['note']}" if rec["note"] else ""))
                st.info("💡 全部巡完後，請點上方「**步驟二：確認並送出**」進行最後確認與發送。")

        else:
            if st.session_state.submit_done and st.session_state.last_submit_result:
                result = st.session_state.last_submit_result
                st.success(result.get("message", "全部送出成功！感謝您辛苦巡堂！"))
                if result.get("folder_url"):
                    st.markdown(f"### 📁 [點此開啟本次雲端歸檔資料夾]({result['folder_url']})")
                if result.get("pdf_url"):
                    st.markdown(f"### 🖨️ [點此開啟並直接列印彙整巡堂紀錄表 (PDF)]({result['pdf_url']})")
                if result.get("word_url"):
                    st.markdown(f"### 📝 [點此下載可編輯彙整 Word 檔 (.docx)]({result['word_url']})")
                st.divider()
                if st.button("🔄 開始新的一次巡堂", use_container_width=True, type="primary"):
                    st.session_state.submit_done = False
                    st.session_state.last_submit_result = None
                    st.session_state.patrol_step = "fill"
                    st.rerun()
            else:
                st.markdown(f"### 本次巡堂暫存清單（共 {len(sorted_items)} 筆）")

                if not sorted_items:
                    st.info("目前尚未暫存任何紀錄，請先回「步驟一：巡堂填寫」新增紀錄。")
                else:
                    for loc, rec in sorted_items:
                        col_info, col_edit, col_del = st.columns([6, 1, 1])
                        with col_info:
                            badge_icon = "⚠️" if rec["status"] == "有異常狀況" else "✅"
                            photo_tag = " 📷（已附照片）" if rec.get("photo_b64") else ""
                            st.markdown(f"{badge_icon} **{rec['location']}**（{rec['period']}）｜ {rec['details']}{photo_tag}" + (f" ｜ 備註：{rec['note']}" if rec["note"] else ""))
                        with col_edit:
                            if st.button("✏️", key=f"edit_{loc}", help=f"編修 {loc}"):
                                st.session_state.pending_edit = (loc, rec)
                                st.rerun()
                        with col_del:
                            if st.button("🗑️", key=f"del_{loc}", help=f"移除 {loc}"):
                                del st.session_state.temp_records[loc]
                                auto_save_draft_if_needed(force=True)
                                st.rerun()

                    st.divider()
                    confirm_send = st.checkbox("我已巡堂完畢，確認以上紀錄皆無誤，準備正式送出")

                    if st.button("🚀 結束巡堂並一次送出全部紀錄", use_container_width=True, type="primary", disabled=not confirm_send):
                        ordered_records = [rec for _, rec in sorted_items]
                        submit_now = datetime.now(tw_tz)
                        payload = {
                            "action": "submit_batch",
                            "username": user["username"],
                            "timestamp": submit_now.strftime("%Y-%m-%d %H:%M:%S"),
                            "month": str(submit_now.month),
                            "day": str(submit_now.day),
                            "weekday": weekday_map[submit_now.weekday()],
                            "inspector": user["name"],
                            "role": user["role"],
                            "records": ordered_records
                        }
                        with st.spinner("正在排隊寫入試算表、上傳照片、生成彙整檔案並安排導師通知..."):
                            try:
                                res = requests.post(APPS_SCRIPT_URL, json=payload, timeout=60)
                                if res.status_code != 200 or "application/json" not in res.headers.get("Content-Type", ""):
                                    st.error(f"⚠️ 送出異常！伺服器回應狀態碼：{res.status_code}")
                                else:
                                    result = res.json()
                                    if result.get("status") == "success":
                                        st.balloons()
                                        st.toast(f"感謝 {user['name']} {user['role']} 辛苦巡堂！", icon="🎉")
                                        st.session_state.temp_records = {}
                                        st.session_state.last_saved_json = "{}"
                                        st.session_state.last_save_label = "已送出並清空"
                                        st.session_state.submit_done = True
                                        st.session_state.last_submit_result = result
                                        st.rerun()
                                    else:
                                        st.error(format_friendly_error(result.get("message", "送出失敗")))
                            except Exception as e:
                                st.error(format_friendly_error(e))

st.markdown('<div class="footer-credit">創作者：余鼎元 丨 AI輔助生成</div>', unsafe_allow_html=True)
