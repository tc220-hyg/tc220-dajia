import streamlit as st
import requests
from datetime import datetime, timezone, timedelta

# ===== 請填入您在 Google Apps Script 部署後的網址（必須是 /exec 結尾） =====
APPS_SCRIPT_URL = "https://script.google.com/macros/s/AKfycbzzofAYsZwvezrOjp2LIJ57vDvNW_ddU8FY2gyNjlEE7LbeErQUbE9COPLtwbrDwg8UZg/exec"
# ========================================================================

st.set_page_config(page_title="大甲高中電子巡堂系統", page_icon="🏫", layout="centered")

# 側邊欄：字體大小自行調整
with st.sidebar:
    st.header("⚙️ 介面設定")
    status_font_size = st.slider("「巡堂狀況」文字大小 (px)", min_value=16, max_value=32, value=22, step=2)

# 動態注入 CSS 放大「巡堂狀況」區塊的文字與勾選框
st.markdown(f"""
<style>
div[data-testid="stRadio"] label p,
div[data-testid="stCheckbox"] label p {{
    font-size: {status_font_size}px !important;
    font-weight: 600 !important;
    line-height: 1.5 !important;
}}
div[data-testid="stCheckbox"] input,
div[data-testid="stRadio"] input {{
    transform: scale(1.25);
    margin-right: 8px;
}}
</style>
""", unsafe_allow_html=True)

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
if "show_welcome" not in st.session_state:
    st.session_state.show_welcome = False

st.title("🏫 臺中市立大甲高級中等學校")
st.subheader("電子巡堂紀錄系統")

# 階段 1：首頁
if not st.session_state.started and st.session_state.user is None:
    st.info(f"現在時間：{now.strftime('%Y-%m-%d %H:%M')} (星期{weekday_str})")
    if st.button("🚀 開始巡堂", use_container_width=True, type="primary"):
        st.session_state.started = True
        st.rerun()

# 階段 2：登入畫面
elif st.session_state.started and st.session_state.user is None:
    st.markdown("### 主管登入")
    st.caption("提醒：連續錯誤 3 次將鎖定 5 分鐘，4～6 次鎖定 10 分鐘，以此類推。")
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
                        if res.status_code != 200 or "application/json" not in res.headers.get("Content-Type", ""):
                            st.error(f"連線異常！狀態碼：{res.status_code}")
                        else:
                            data = res.json()
                            if data.get("status") == "success":
                                st.session_state.user = data["user"]
                                st.session_state.show_welcome = True
                                st.rerun()
                            else:
                                st.error(data.get("message", "登入失敗"))
                    except Exception as e:
                        st.error(f"連線錯誤：{e}")

# 階段 3：巡堂紀錄填報畫面
elif st.session_state.user is not None:
    user = st.session_state.user

    # 登入歡迎訊息
    if st.session_state.show_welcome:
        st.toast(f"🎉 歡迎 {user['name']} {user['role']}，辛苦您了！", icon="👋")
        st.session_state.show_welcome = False

    st.success(f"👋 歡迎 **{user['name']}**（{user['role']}）辛苦了！ | 報表時間：{now.strftime('%m/%d %H:%M')} (星期{weekday_str})")

    if st.button("登出"):
        st.session_state.user = None
        st.session_state.started = False
        st.rerun()

    st.divider()

    # 1. 節次選擇
    period = st.selectbox(
        "選擇節次",
        ["早自習", "第1節", "第2節", "第3節", "第4節", "午休", "第5節", "第6節", "第7節", "第8節", "放學後"]
    )

    # 2. 篩選班級
    st.markdown("#### 巡堂場所 / 班級篩選")
    c1, c2 = st.columns(2)
    with c1:
        grade = st.selectbox("年級", [1, 2, 3], format_func=lambda x: f"{x} 年級")
    with c2:
        class_num = st.selectbox("班級", list(range(1, 15)), format_func=lambda x: f"{x} 班")

    location = f"{grade}年{class_num}班"
    st.caption(f"目前選擇場所：**{location}**")

    # 3. 巡堂狀況（互斥單選：選正常不會出現複選與異常紀錄；選異常才展開）
    st.markdown("#### 巡堂狀況")
    st.caption("（如需調整下方選項文字大小，可點選左上角 `>>` 展開側邊欄滑桿調整）")
    status_choice = st.radio(
        "請選擇現場狀況",
        ["✅ 正常無狀況", "⚠️ 有異常狀況"],
        horizontal=True,
        label_visibility="collapsed"
    )

    is_abnormal = (status_choice == "⚠️ 有異常狀況")
    issues_selected = []
    note = ""

    if is_abnormal:
        st.write("請勾選現場發現的異常狀況（可複選）：")
        col_a, col_b = st.columns(2)
        with col_a:
            if st.checkbox("窗簾未開"): issues_selected.append("窗簾未開")
            if st.checkbox("學生打球"): issues_selected.append("學生打球")
            if st.checkbox("電燈未關"): issues_selected.append("電燈未關")
        with col_b:
            if st.checkbox("電扇未關"): issues_selected.append("電扇未關")
            if st.checkbox("冷氣未關"): issues_selected.append("冷氣未關")
            if st.checkbox("門未關"): issues_selected.append("門未關")

        other_issue = st.text_input("其他狀況補充（選填）")
        if other_issue.strip():
            issues_selected.append(other_issue.strip())

        note = st.text_area("會辦處理狀況 / 備註（選填）", placeholder="例如：已提醒任課老師與班長立即改善")

    # 4. 送出表單
    if st.button("📤 送出並通知", use_container_width=True, type="primary"):
        if is_abnormal and not issues_selected:
            st.warning("選擇「有異常狀況」時，請至少勾選或填寫一項狀況！")
        else:
            status_text = "有異常狀況" if is_abnormal else "正常無狀況"
            details_text = "、".join(issues_selected) if is_abnormal else "正常無狀況"

            payload = {
                "action": "submit",
                "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
                "month": str(now.month),
                "day": str(now.day),
                "weekday": weekday_str,
                "inspector": user["name"],
                "role": user["role"],
                "period": period,
                "location": location,
                "status": status_text,
                "details": details_text,
                "note": note if is_abnormal else ""
            }

            with st.spinner("正在寫入巡堂紀錄表並發送通知..."):
                try:
                    res = requests.post(APPS_SCRIPT_URL, json=payload, timeout=30)
                    if res.status_code != 200 or "application/json" not in res.headers.get("Content-Type", ""):
                        st.error(f"送出異常！狀態碼：{res.status_code}")
                    else:
                        result = res.json()
                        if result.get("status") == "success":
                            st.success(result.get("message", "送出成功！"))
                            if result.get("pdf_url"):
                                st.markdown(f"### 🖨️ [點此開啟並直接列印巡堂紀錄表 (PDF)]({result['pdf_url']})")
                            if result.get("word_url"):
                                st.markdown(f"### 📝 [點此下載可編輯 Word 檔 (.docx)]({result['word_url']})")
                        else:
                            st.error(result.get("message", "送出失敗"))
                except Exception as e:
                    st.error(f"送出時發生錯誤：{e}")
