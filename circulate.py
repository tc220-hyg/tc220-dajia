import streamlit as st
import requests
from datetime import datetime, timezone, timedelta

# ===== 請填入您在 Google Apps Script 部署後的網址（必須是 /exec 結尾） =====
APPS_SCRIPT_URL = "https://script.google.com/macros/s/AKfycbzzofAYsZwvezrOjp2LIJ57vDvNW_ddU8FY2gyNjlEE7LbeErQUbE9COPLtwbrDwg8UZg/exec"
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
                        if res.status_code != 200 or "application/json" not in res.headers.get("Content-Type", ""):
                            st.error(f"連線異常！Google 回傳的不是 JSON（狀態碼：{res.status_code}）")
                            st.caption("以下是 Google 回傳的實際內容（前 500 字）：")
                            st.code(res.text[:500])
                        else:
                            data = res.json()
                            if data.get("status") == "success":
                                st.session_state.user = data["user"]
                                st.rerun()
                            else:
                                st.error(data.get("message", "登入失敗"))
                    except Exception as e:
                        st.error(f"連線錯誤：{e}")

# 階段 3：巡堂紀錄填報畫面
elif st.session_state.user is not None:
    user = st.session_state.user
    st.success(f"歡迎，**{user['name']}**（{user['role']}） | 報表時間：{now.strftime('%m/%d %H:%M')} (星期{weekday_str})")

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

    # 2. 篩選班級 (1~3年級, 1~14班)
    st.markdown("#### 巡堂場所 / 班級篩選")
    c1, c2 = st.columns(2)
    with c1:
        grade = st.selectbox("年級", [1, 2, 3], format_func=lambda x: f"{x} 年級")
    with c2:
        class_num = st.selectbox("班級", list(range(1, 15)), format_func=lambda x: f"{x} 班")
    
    location = f"{grade}年{class_num}班"
    st.caption(f"目前選擇場所：**{location}**")

    # 3. 狀況勾選
    st.markdown("#### 巡堂狀況")
    is_normal = st.checkbox("✅ 正常無狀況", value=True)

    issues_selected = []
    if not is_normal:
        st.write("請勾選現場發現的狀況（可複選）：")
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
    if st.button("📤 送出並通知教學組長", use_container_width=True, type="primary"):
        if not is_normal and not issues_selected:
            st.warning("若未勾選「正常無狀況」，請至少勾選或填寫一項狀況！")
        else:
            status_text = "正常" if is_normal else "有狀況"
            details_text = "正常無狀況" if is_normal else "、".join(issues_selected)
            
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
                "note": note
            }

            with st.spinner("正在寫入巡堂紀錄表並通知教學組長..."):
                try:
                    res = requests.post(APPS_SCRIPT_URL, json=payload, timeout=30)
                    
                    # 檢查 Google 是否回傳真正的 JSON
                    if res.status_code != 200 or "application/json" not in res.headers.get("Content-Type", ""):
                        st.error(f"送出異常！Google 回傳的不是 JSON（狀態碼：{res.status_code}）")
                        st.code(res.text[:500])
                    else:
                        result = res.json()
                        if result.get("status") == "success":
                            st.success(result.get("message", "送出成功！"))
                            if result.get("pdf_url"):
                                st.markdown(f"### 🖨️ [點此開啟並直接列印巡堂紀錄表 (PDF)]({result['pdf_url']})")
                        else:
                            st.error(result.get("message", "送出失敗"))
                except Exception as e:
                    st.error(f"送出時發生錯誤：{e}")
