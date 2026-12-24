import streamlit as st
import requests
from datetime import datetime, timezone, timedelta

# ===== 請填入您在 Google Apps Script 部署後的網址（必須是 /exec 結尾） =====
APPS_SCRIPT_URL = "https://script.google.com/macros/s/您的部署ID/exec"
# ========================================================================

st.set_page_config(page_title="大甲高中電子巡堂系統", page_icon="🏫", layout="centered")

# 取得台灣時間 (UTC+8)
tw_tz = timezone(timedelta(hours=8))
now = datetime.now(tw_tz)
weekday_map = {0: "一", 1: "二", 2: "三", 3: "四", 4: "五", 5: "六", 6: "日"}
weekday_str = weekday_map[now.weekday()]

# 初始化 Session State
if "started" not in st.session_state:
    st.session_state.started = False
if "user" not in st.session_state:
    st.session_state.user = None

st.title("🏫 臺中市立大甲高級中等學校")
st.subheader("電子巡堂紀錄系統")

# 階段 1：首頁 - 點選「開始巡堂」
if not st.session_state.started and st.session_state.user is None:
    st.info(f"現在時間：{now.strftime('%Y-%m-%d %H:%M')} (星期{weekday_str})")
    if st.button("🚀 開始巡堂", use_container_width=True, type="primary"):
        st.session_state.started = True
        st.rerun()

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
                with st.spinner("驗證中..."):
                    try:
                        res = requests.post(APPS_SCRIPT_URL, json={
                            "action": "login",
                            "username": username,
                            "password": password
                        }, timeout=20)
                        
                        # 檢查 Google 是否回傳真正的 JSON
                        if res.status_code != 200 or "application/json" not in res.headers.get("Content
