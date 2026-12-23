import os
import urllib.parse
import folium
from geopy.distance import geodesic
from geopy.geocoders import Nominatim
import pandas as pd
import requests
import streamlit as st
from streamlit_folium import st_folium

# 獨立資料檔
DATA_FILE = "houses_for_sale.csv"

# 純距離（公尺）級距標籤與對應分數
DIST_LEVELS = ["未填", "超近(400m內)", "算近(1000m內)", "偏遠(超過1km)"]
LEVEL_SCORES = {
    "超近(400m內)": 3,
    "算近(1000m內)": 2,
    "偏遠(超過1km)": 0,
    "未填": 0,
}

# 所有地標與生活機能項目
LANDMARK_ITEMS = [
    ("捷運", "捷運級距"),
    ("學校", "學校級距"),
    ("超市", "超市級距"),
    ("大賣場", "大賣場級距"),
    ("超商", "超商級距"),
    ("餐廳", "餐廳級距"),
    ("小吃店", "小吃店級距"),
    ("火車站", "火車站級距"),
    ("夜市", "夜市級距"),
    ("公園", "公園級距"),
]
LANDMARK_COLS = [col for _, col in LANDMARK_ITEMS]
LANDMARK_MAP = dict(LANDMARK_ITEMS)

COLUMNS = (
    [
        "物件名稱",
        "區域",
        "地址或地標",
        "緯度",
        "經度",
        "銷售來源",
        "總價(萬)",
        "總坪數",
        "車位價(萬)",
        "車位坪數",
        "屋齡(年)",
        "公設比(%)",
        "近捷運",
        "近學校",
    ]
    + LANDMARK_COLS
    + [
        "屋主稱呼",
        "屋主電話",
        "屋主Line",
        "仲介姓名",
        "仲介電話",
        "仲介Line",
        "扣除車位真實單價(萬/坪)",
        "預估2成自備款(萬)",
        "591連結",
        "樂屋網連結",
        "永慶連結",
        "信義連結",
        "其他連結",
        "看房備註",
    ]
)

NUMERIC_COLS = [
    "緯度",
    "經度",
    "總價(萬)",
    "總坪數",
    "車位價(萬)",
    "車位坪數",
    "屋齡(年)",
    "公設比(%)",
    "扣除車位真實單價(萬/坪)",
    "預估2成自備款(萬)",
]

SITE_COLUMNS = [
    ("591房屋交易", "591連結"),
    ("樂屋網", "樂屋網連結"),
    ("永慶房仲網", "永慶連結"),
    ("信義房屋", "信義連結"),
    ("其他平台／屋主貼文", "其他連結"),
]


def load_data():
  """讀取 CSV 資料；自動補齊新欄位，並完整相容舊版勾選／公尺／分鐘標籤"""
  if os.path.exists(DATA_FILE):
    df = pd.read_csv(DATA_FILE)

    old_to_new_label = {
        "超近(5分內)": "超近(400m內)",
        "算近(10分內)": "算近(1000m內)",
        "偏遠": "偏遠(超過1km)",
    }

    for label, level_col in LANDMARK_ITEMS:
      if level_col not in df.columns:
        df[level_col] = "未填"
        old_flag = f"近{label}"
        old_dist = f"{label}距離(公尺)"
        for idx, row in df.iterrows():
          d_val = (
              pd.to_numeric(row[old_dist], errors="coerce")
              if old_dist in df.columns
              else pd.NA
          )
          if pd.notna(d_val) and d_val > 0:
            if d_val <= 400:
              df.at[idx, level_col] = "超近(400m內)"
            elif d_val <= 1000:
              df.at[idx, level_col] = "算近(1000m內)"
            else:
              df.at[idx, level_col] = "偏遠(超過1km)"
          elif old_flag in df.columns and str(row[old_flag]).strip() == "有":
            df.at[idx, level_col] = "算近(1000m內)"
          elif (
              label in ["捷運", "學校"]
              and old_flag in df.columns
              and str(row[old_flag]).strip() not in ["", "nan"]
          ):
            df.at[idx, level_col] = "算近(1000m內)"
      else:
        df[level_col] = df[level_col].replace(old_to_new_label)

    for col in COLUMNS:
      if col not in df.columns:
        df[col] = "未填" if col in LANDMARK_COLS else ""

    df = df[COLUMNS].fillna("")
    # 確保級距欄位空白時統一顯示「未填」
    for col in LANDMARK_COLS:
      df[col] = df[col].replace("", "未填")
    return df
  return pd.DataFrame(columns=COLUMNS)


def save_data(df):
  """把表格存回 CSV（使用 utf-8-sig 確保 Excel 打開不亂碼）"""
  df.to_csv(DATA_FILE, index=False, encoding="utf-8-sig")


def normalize_url(raw_url):
  """確保網址有 http:// 或 https:// 開頭，避免點擊變成無效連結"""
  link = str(raw_url).strip()
  if not link:
    return ""
  if not link.startswith(("http://", "https://")):
    return "https://" + link
  return link


def level_badge(level_str):
  """將距離級距顯示為好讀的小標籤"""
  if level_str == "超近(400m內)":
    return "🟢 超近(400m內)"
  if level_str == "算近(1000m內)":
    return "🟡 算近(1000m內)"
  if level_str == "偏遠(超過1km)":
    return "⚪ 偏遠(超過1km)"
  return "⬜ 未填"


@st.cache_data(show_spinner=False)
def geocode_place(query_text):
  """使用免費 OpenStreetMap 將台灣地標或地址轉成 (緯度, 經度)"""
  text = str(query_text).strip()
  if not text:
    return None
  geolocator = Nominatim(user_agent="my_house_finder_app_tw")
  try:
    location = geolocator.geocode(f"台灣 {text}", timeout=10)
    if location:
      return (location.latitude, location.longitude)
    location = geolocator.geocode(text, timeout=10)
    if location:
      return (location.latitude, location.longitude)
  except Exception:
    return None
  return None


@st.cache_data(show_spinner=False)
def get_walking_route(origin_lat, origin_lon, dest_lat, dest_lon):
  """使用免費 OSRM 計算實際步行距離、走路時間，並回傳道路路線座標"""
  url = (
      f"https://router.project-osrm.org/route/v1/foot/"
      f"{origin_lon},{origin_lat};{dest_lon},{dest_lat}"
      f"?overview=full&geometries=geojson"
  )
  try:
    resp = requests.get(url, timeout=8)
    if resp.status_code == 200:
      data = resp.json()
      if data.get("routes"):
        route = data["routes"][0]
        dist_m = route["distance"]
        dur_sec = route["duration"]
        walk_min = max(1, round(dur_sec / 60))
        # GeoJSON 是 [lon, lat]，Folium 需要 (lat, lon)
        raw_coords = route["geometry"]["coordinates"]
        route_coords = [(lat, lon) for lon, lat in raw_coords]
        return round(dist_m / 1000, 2), walk_min, "實際步行", route_coords
  except Exception:
    pass

  # 備援：若路線伺服器無回應，改用直線距離與虛線
  straight_km = round(
      geodesic((origin_lat, origin_lon), (dest_lat, dest_lon)).km, 2
  )
  est_min = max(1, round((straight_km * 1000) / 75))
  return (
      straight_km,
      est_min,
      "直線估算",
      [(origin_lat, origin_lon), (dest_lat, dest_lon)],
  )


# --- 網頁標題設定 ---
st.set_page_config(page_title="自用買房看屋助手", page_icon="🏠", layout="wide")
st.title("🏠 自用買房看屋助手")
st.caption(
    "無會員制・資料存於本機 CSV｜地標採「距離級距＋加分排序」，地圖支援實際藍色步行路線"
)

# --- 側邊欄：範圍設定與 CSV 還原 ---
with st.sidebar:
  st.header("🔍 找房範圍設定")
  expand_taoyuan = st.toggle("擴大到桃園全區", value=False)
  if expand_taoyuan:
    area_options = [
        "桃園八德",
        "桃園大溪",
        "桃園區",
        "中壢區",
        "平鎮區",
        "龜山區",
        "蘆竹區",
        "龍潭區",
        "楊梅區",
        "其他區域",
    ]
    st.info("目前範圍：**桃園全區**（含八德、大溪）")
  else:
    area_options = ["桃園八德", "桃園大溪"]
    st.success("目前範圍：**八德區、大溪區**")

  st.divider()
  st.header("📤 還原舊資料")
  st.caption("免費雲端主機休眠後資料可能清空，可上傳先前下載的 CSV 還原。")
  uploaded_csv = st.file_uploader("選擇 CSV 備份檔", type=["csv"])
  if uploaded_csv is not None:
    if st.button("✅ 確認還原此份 CSV"):
      try:
        uploaded_df = pd.read_csv(uploaded_csv)
        save_data(uploaded_df)
        st.success("已成功還原資料！")
      except Exception as e:
        st.error(f"還原失敗：{e}")

# --- 區塊 0：一鍵找房連結（八德／大溪／桃園） ---
with st.expander("🔗 一鍵跳轉各大售屋網找房（八德／大溪／桃園）", expanded=True):
  quick_areas = (
      ["八德區", "大溪區", "桃園區"] if expand_taoyuan else ["八德區", "大溪區"]
  )
  selected_quick_area = st.radio(
      "選擇想逛的區域：",
      options=quick_areas,
      horizontal=True,
  )
  kw = f"桃園市{selected_quick_area}"
  encoded_kw = urllib.parse.quote(kw)

  section_map = {
      "桃園區": "section=66",
      "八德區": "section=73",
      "大溪區": "section=74",
  }
  target_urls = {
      "591": f"https://sale.591.com.tw/list?type=2&region=6&{section_map.get(selected_quick_area, '')}",
      "樂屋網": f"https://www.rakuya.com.tw/sell/result?city=4&keyword={encoded_kw}",
      "永慶": f"https://buy.yungching.com.tw/list/{encoded_kw}_p",
      "信義": f"https://www.sinyi.com.tw/buy/list/{encoded_kw}-keyword",
      "實價登錄": "https://lvr.land.moi.gov.tw/",
  }

  # 一鍵更新與檢查按鈕
  if st.button("🔄 更新快取並檢查目前網址狀態", use_container_width=True):
    st.cache_data.clear()
    status_msgs = []
    headers = {"User-Agent": "Mozilla/5.0"}
    for site_name, site_url in target_urls.items():
      try:
        r = requests.head(
            site_url, headers=headers, timeout=5, allow_redirects=True
        )
        if r.status_code < 400:
          status_msgs.append(f"✅ {site_name} 正常")
        elif r.status_code in (403, 405):
          status_msgs.append(
              f"🟡 {site_name} 有防爬蟲保護（但手機直接點通常正常）"
          )
        else:
          status_msgs.append(f"⚠️ {site_name} 可能失效（代碼 {r.status_code}）")
      except Exception:
        status_msgs.append(f"⚠️ {site_name} 連線逾時")
    st.info(" ｜ ".join(status_msgs))

  b1, b2, b3, b4, b5 = st.columns(5)
  with b1:
    st.link_button(
        f"🏠 591 ({selected_quick_area})",
        target_urls["591"],
        use_container_width=True,
    )
  with b2:
    st.link_button(
        f"🏘️ 樂屋網 ({selected_quick_area})",
        target_urls["樂屋網"],
        use_container_width=True,
    )
  with b3:
    st.link_button(
        f"🏡 永慶 ({selected_quick_area})",
        target_urls["永慶"],
        use_container_width=True,
    )
  with b4:
    st.link_button(
        f"🏢 信義 ({selected_quick_area})",
        target_urls["信義"],
        use_container_width=True,
    )
  with b5:
    st.link_button(
        "📊 實價登錄", target_urls["實價登錄"], use_container_width=True
    )

# --- 區塊 1：新增看房物件（表單） ---
with st.expander("➕ 新增看房物件", expanded=False):
  with st.form("add_house_form", clear_on_submit=True):
    col1, col2, col3, col4 = st.columns(4)

    with col1:
      name = st.text_input("物件名稱*", placeholder="例如：八德陽光社區 3F")
      area = st.selectbox("區域", options=area_options)
      seller_type = st.selectbox(
          "銷售來源", ["仲介賣", "屋主自售", "建商直售"]
      )
    with col2:
      total_price = st.number_input("總價（萬）", min_value=0.0, step=10.0)
      total_ping = st.number_input("總坪數", min_value=0.0, step=0.5)
    with col3:
      parking_price = st.number_input(
          "車位價格（萬，沒有填 0）", min_value=0.0, step=10.0
      )
      parking_ping = st.number_input(
          "車位坪數（沒有填 0）", min_value=0.0, step=0.5
      )
    with col4:
      house_age = st.number_input("屋齡（年）", min_value=0.0, step=1.0)
      public_ratio = st.number_input(
          "公設比（%）", min_value=0.0, max_value=100.0, step=0.5
      )

    address_text = st.text_input(
        "地址或附近地標（給地圖定位用，選填）",
        placeholder="例如：桃園市八德區介壽路二段 或 八德國中",
    )

    col_mrt, col_school = st.columns(2)
    with col_mrt:
      near_mrt = st.text_input("捷運站名稱（選填）", placeholder="例如：G01站")
    with col_school:
      near_school = st.text_input(
          "學校／學區名稱（選填）", placeholder="例如：八德國小、八德國中"
      )

    st.markdown(
        "**🏪 附近地標距離級距**（選填：超近 400m 內／算近 1000m 內／偏遠）"
    )
    landmark_inputs = {}
    grid_cols = st.columns(5)
    for i, (label, level_col) in enumerate(LANDMARK_ITEMS):
      with grid_cols[i % 5]:
        landmark_inputs[level_col] = st.selectbox(
            label,
            options=DIST_LEVELS,
            key=f"lvl_{label}",
        )

    st.markdown("**📞 可聯絡的人（選填）**")
    c_owner, c_agent = st.columns(2)
    with c_owner:
      st.caption("屋主資訊")
      owner_name = st.text_input("屋主稱呼", placeholder="例如：陳太太")
      owner_phone = st.text_input(
          "屋主電話（包含手機）", placeholder="例如：0912-345-678"
      )
      owner_line = st.text_input("屋主 Line ID", placeholder="例如：chen888")
    with c_agent:
      st.caption("仲介資訊")
      agent_name = st.text_input(
          "仲介姓名／分店", placeholder="例如：永慶八德店 王先生"
      )
      agent_phone = st.text_input(
          "仲介電話（包含手機）", placeholder="例如：0987-654-321"
      )
      agent_line = st.text_input("仲介 Line ID", placeholder="例如：wang_house")

    st.markdown("**🔗 上架在售網站連結（選填）**")
    lcol1, lcol2, lcol3 = st.columns(3)
    with lcol1:
      url_591 = st.text_input("591 連結", placeholder="https://...")
      url_yungching = st.text_input("永慶連結", placeholder="https://...")
    with lcol2:
      url_rakuya = st.text_input("樂屋網連結", placeholder="https://...")
      url_sinyi = st.text_input("信義連結", placeholder="https://...")
    with lcol3:
      url_other = st.text_input(
          "其他平台連結（如 FB／好房網）", placeholder="https://..."
      )

    note = st.text_area(
        "看房備註", placeholder="例如：採光好、客廳面公園、管理費合理"
    )

    submitted = st.form_submit_button("💾 計算並儲存物件", type="primary")

    if submitted:
      if not name.strip():
        st.error("請至少填寫「物件名稱」喔！")
      else:
        house_ping = total_ping - parking_ping
        house_price = total_price - parking_price
        real_unit_price = (
            round(house_price / house_ping, 2) if house_ping > 0 else 0
        )
        down_payment = round(total_price * 0.2, 1)

        coords = geocode_place(address_text) if address_text.strip() else None
        lat_val = coords[0] if coords else ""
        lon_val = coords[1] if coords else ""

        row_data = {
            "物件名稱": name.strip(),
            "區域": area.strip(),
            "地址或地標": address_text.strip(),
            "緯度": lat_val,
            "經度": lon_val,
            "銷售來源": seller_type,
            "總價(萬)": total_price,
            "總坪數": total_ping,
            "車位價(萬)": parking_price,
            "車位坪數": parking_ping,
            "屋齡(年)": house_age,
            "公設比(%)": public_ratio,
            "近捷運": near_mrt.strip(),
            "近學校": near_school.strip(),
            "屋主稱呼": owner_name.strip(),
            "屋主電話": owner_phone.strip(),
            "屋主Line": owner_line.strip(),
            "仲介姓名": agent_name.strip(),
            "仲介電話": agent_phone.strip(),
            "仲介Line": agent_line.strip(),
            "扣除車位真實單價(萬/坪)": real_unit_price,
            "預估2成自備款(萬)": down_payment,
            "591連結": normalize_url(url_591),
            "樂屋網連結": normalize_url(url_rakuya),
            "永慶連結": normalize_url(url_yungching),
            "信義連結": normalize_url(url_sinyi),
            "其他連結": normalize_url(url_other),
            "看房備註": note.strip(),
        }
        row_data.update(landmark_inputs)

        df = load_data()
        df = pd.concat([df, pd.DataFrame([row_data])], ignore_index=True)
        save_data(df)

        coord_msg = (
            "已自動取得地圖座標"
            if coords
            else "尚未取得座標（未填地址或查無地標）"
        )
        st.success(
            f"✅ 已成功儲存「{name}」（{seller_type}）！｜真實單價：**{real_unit_price}"
            f" 萬/坪**｜{coord_msg}"
        )

# 讀取目前所有資料
df = load_data()

# --- 區塊 2：🗺️ 地標實際步行距離地圖查詢（含藍色步行路線） ---
st.subheader("🗺️ 地標距離地圖查詢（實際道路步行距離）")
with st.container(border=True):
  mcol1, mcol2, mcol3 = st.columns([2, 1, 2])
  with mcol1:
    center_name = st.text_input(
        "輸入中心地標或地址", value="八德國中", placeholder="例如：八德國中"
    )
  with mcol2:
    target_km = st.number_input(
        "步行距離（公里）", min_value=0.1, max_value=20.0, value=1.0, step=0.1
    )
  with mcol3:
    search_mode = st.radio(
        "選擇地圖篩選模式",
        [
            "模式 1：步行約 X 公里處（±200公尺環帶）",
            "模式 2：以中心出發步行 X 公里內（全部範圍）",
        ],
    )

  if df.empty:
    st.info("目前還沒有已存的房源，先在上方新增幾筆並填寫「地址或地標」吧！")
  else:
    center_coords = geocode_place(center_name)
    if not center_coords:
      st.warning(
          f"找不到「{center_name}」的座標，試著加上縣市名稱（例如：桃園市八德國中）。"
      )
    else:
      c_lat, c_lon = center_coords
      m = folium.Map(location=[c_lat, c_lon], zoom_start=14)

      folium.Marker(
          [c_lat, c_lon],
          popup=f"中心點：{center_name}",
          tooltip=center_name,
          icon=folium.Icon(color="red", icon="star"),
      ).add_to(m)

      tolerance_km = 0.2
      if "模式 1" in search_mode:
        outer_r = (target_km + tolerance_km) * 1000
        inner_r = max(0, (target_km - tolerance_km) * 1000)
        folium.Circle(
            [c_lat, c_lon],
            radius=outer_r,
            color="#ff7800",
            fill=True,
            fill_opacity=0.10,
        ).add_to(m)
        if inner_r > 0:
          folium.Circle(
              [c_lat, c_lon],
              radius=inner_r,
              color="#ff7800",
              fill=True,
              fill_color="#ffffff",
              fill_opacity=0.6,
          ).add_to(m)
      else:
        folium.Circle(
            [c_lat, c_lon],
            radius=target_km * 1000,
            color="#3186cc",
            fill=True,
            fill_opacity=0.12,
        ).add_to(m)

      matched_houses = []
      for idx, row in df.iterrows():
        lat = pd.to_numeric(row["緯度"], errors="coerce")
        lon = pd.to_numeric(row["經度"], errors="coerce")
        if pd.isna(lat) or pd.isna(lon):
          continue

        # 接收 4 個回傳值（含藍色路線座標 route_coords）
        dist_km, walk_min, calc_type, route_coords = get_walking_route(
            c_lat, c_lon, lat, lon
        )

        if "模式 1" in search_mode:
          is_match = (
              (target_km - tolerance_km)
              <= dist_km
              <= (target_km + tolerance_km)
          )
        else:
          is_match = dist_km <= target_km

        if is_match:
          matched_houses.append({
              "物件名稱": row["物件名稱"],
              "實際距離(公里)": dist_km,
              "走路時間": f"約 {walk_min} 分鐘",
              "計算方式": calc_type,
              "總價(萬)": row["總價(萬)"],
              "銷售來源": row["銷售來源"],
              "地址或地標": row["地址或地標"],
          })

          # 畫出實際步行藍色路線（若為備援直線則用虛線表示）
          folium.PolyLine(
              locations=route_coords,
              color="#1f77b4",
              weight=4,
              opacity=0.8,
              dash_array="6, 6" if calc_type == "直線估算" else None,
              tooltip=f"前往 {row['物件名稱']}：{dist_km} km / 約 {walk_min} 分鐘",
          ).add_to(m)

          folium.Marker(
              [lat, lon],
              popup=(
                  f"<b>{row['物件名稱']}</b><br>"
                  f"距離：{dist_km} 公里（{calc_type}）<br>"
                  f"走路：約 {walk_min} 分鐘<br>"
                  f"總價：{row['總價(萬)']} 萬"
              ),
              tooltip=f"{row['物件名稱']} ({dist_km} km / 約{walk_min}分)",
              icon=folium.Icon(color="blue", icon="home"),
          ).add_to(m)

      st_folium(m, width=None, height=450, returned_objects=[])

      if matched_houses:
        st.success(f"共找到 **{len(matched_houses)}** 筆符合條件的已存房源：")
        st.dataframe(
            pd.DataFrame(matched_houses).sort_values("實際距離(公里)"),
            use_container_width=True,
            hide_index=True,
        )
      else:
        st.info(
            "這個步行距離範圍內目前沒有找到有座標的已存房源（請確認房源有填寫「地址或地標」）。"
        )

# --- 區塊 3：已存物件清單（必備條件硬篩選 ＋ 在意地標加分排序） ---
st.subheader("📋 我的看房清單")
if df.empty:
  st.info("目前還沒有任何看房紀錄，先在上面新增一筆吧！")
else:
  landmark_labels = [label for label, _ in LANDMARK_ITEMS]

  with st.container(border=True):
    f1, f2 = st.columns(2)
    with f1:
      must_have = st.multiselect(
          "🔒 必備條件（硬篩選，最多選 2 個）",
          options=landmark_labels,
          max_selections=2,
          placeholder="例如：一定要超近/算近「火車站」（少一個就會被隱藏）",
      )
    with f2:
      preferred = st.multiselect(
          "⭐ 我在意的地標（加分排序，不會藏起房子）",
          options=landmark_labels,
          placeholder="例如：勾選「公園、超市、超商」，符合越多排越前面",
      )

    f3, f4 = st.columns(2)
    with f3:
      source_filter = st.selectbox(
          "銷售來源", ["全部", "仲介賣", "屋主自售", "建商直售"]
      )
    with f4:
      sort_option = st.selectbox(
          "排序方式",
          [
              "優先照「加分符合度」排序",
              "真實單價（由低到高）",
              "總價（由低到高）",
              "屋齡（由新到舊）",
              "公設比（由低到高）",
          ],
      )

  display_df = df.copy()
  for col in NUMERIC_COLS:
    display_df[col] = pd.to_numeric(display_df[col], errors="coerce")

  if source_filter != "全部":
    display_df = display_df[display_df["銷售來源"] == source_filter]

  for req_label in must_have:
    req_col = LANDMARK_MAP[req_label]
    display_df = display_df[
        display_df[req_col].isin(["超近(400m內)", "算近(1000m內)"])
    ]

  if preferred:
    scores = []
    match_counts = []
    for _, row in display_df.iterrows():
      s = 0
      m_cnt = 0
      for p_label in preferred:
        lvl = row[LANDMARK_MAP[p_label]]
        s += LEVEL_SCORES.get(lvl, 0)
        if lvl in ["超近(400m內)", "算近(1000m內)"]:
          m_cnt += 1
      scores.append(s)
      match_counts.append(f"{m_cnt}/{len(preferred)} 項")
    display_df["符合項數"] = match_counts
    display_df["加分積分"] = scores
  else:
    display_df["符合項數"] = "未選加分"
    display_df["加分積分"] = 0

  if sort_option == "優先照「加分符合度」排序":
    display_df = display_df.sort_values(
        by=["加分積分", "扣除車位真實單價(萬/坪)"],
        ascending=[False, True],
        na_position="last",
    )
  elif sort_option == "真實單價（由低到高）":
    display_df = display_df.sort_values(
        by="扣除車位真實單價(萬/坪)", ascending=True, na_position="last"
    )
  elif sort_option == "總價（由低到高）":
    display_df = display_df.sort_values(
        by="總價(萬)", ascending=True, na_position="last"
    )
  elif sort_option == "屋齡（由新到舊）":
    display_df = display_df.sort_values(
        by="屋齡(年)", ascending=True, na_position="last"
    )
  elif sort_option == "公設比（由低到高）":
    display_df = display_df.sort_values(
        by="公設比(%)", ascending=True, na_position="last"
    )

  summary_cols = [
      "物件名稱",
      "符合項數",
      "加分積分",
      "區域",
      "銷售來源",
      "總價(萬)",
      "扣除車位真實單價(萬/坪)",
      "屋齡(年)",
      "公設比(%)",
  ]

  if display_df.empty:
    st.warning("沒有符合「必備條件」的房源喔！試著拿掉一個必備條件看看。")
  else:
    st.dataframe(
        display_df[summary_cols], use_container_width=True, hide_index=True
    )

  # --- 區塊 4：點選房子，查看聯絡人、距離級距與上架網站 ---
  st.subheader("🔎 查看單一物件詳情、距離級距、聯絡人與上架網站")
  view_options = {
      idx: (
          f"{idx + 1}. [{row['區域']}] {row['物件名稱']}"
          f"｜{row['銷售來源']}｜{row['總價(萬)']} 萬"
      )
      for idx, row in df.iterrows()
  }
  picked_idx = st.selectbox(
      "點選一間房子，查看完整資訊：",
      options=list(view_options.keys()),
      format_func=lambda idx: view_options[idx],
  )

  picked = df.loc[picked_idx]
  with st.container(border=True):
    st.markdown(f"### {picked['物件名稱']}（{picked['銷售來源']}）")
    st.write(
        f"**區域**：{picked['區域'] or '未填寫'} ｜ "
        f"**地址/地標**：{picked['地址或地標'] or '未填寫'} ｜ "
        f"**總價**：{picked['總價(萬)']} 萬 ｜ "
        f"**真實單價**：{picked['扣除車位真實單價(萬/坪)']} 萬/坪 ｜ "
        f"**屋齡**：{picked['屋齡(年)'] if picked['屋齡(年)'] != '' else '未填寫'} 年 ｜ "
        f"**公設比**：{picked['公設比(%)'] if picked['公設比(%)'] != '' else '未填寫'}%"
    )
    st.write(
        f"**捷運站**：{picked['近捷運'] or '未填寫'} ｜ "
        f"**學校／學區**：{picked['近學校'] or '未填寫'}"
    )

    st.markdown("**🏪 地標距離級距：**")
    d_cols = st.columns(5)
    for i, (label, level_col) in enumerate(LANDMARK_ITEMS):
      with d_cols[i % 5]:
        st.markdown(f"**{label}**：{level_badge(picked[level_col])}")

    if picked["看房備註"]:
      st.write(f"**看房備註**：{picked['看房備註']}")

    st.markdown("**📞 可聯絡的人：**")
    info_owner, info_agent = st.columns(2)
    with info_owner:
      st.markdown("**屋主**")
      st.write(f"- 稱呼：{picked['屋主稱呼'] or '未填寫'}")
      st.write(f"- 電話（含手機）：{picked['屋主電話'] or '未填寫'}")
      st.write(f"- Line：{picked['屋主Line'] or '未填寫'}")
    with info_agent:
      st.markdown("**仲介**")
      st.write(f"- 姓名／分店：{picked['仲介姓名'] or '未填寫'}")
      st.write(f"- 電話（含手機）：{picked['仲介電話'] or '未填寫'}")
      st.write(f"- Line：{picked['仲介Line'] or '未填寫'}")

    st.markdown("**🔗 目前有上架在售的網站：**")
    found_links = []
    for label, col_name in SITE_COLUMNS:
      link = normalize_url(picked[col_name])
      if link:
        found_links.append((label, link))

    if found_links:
      for label, link in found_links:
        st.markdown(f"- **{label}**：[{link}]({link})")
    else:
      st.caption("目前尚未填入此物件的上架網站連結。")

  csv_bytes = df.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig")
  st.download_button(
      label="📥 下載 Excel 可開啟的 CSV 備份",
      data=csv_bytes,
      file_name="houses_for_sale.csv",
      mime="text/csv",
  )

  # --- 區塊 5：刪除已存物件 ---
  with st.expander("🗑️ 刪除已存物件", expanded=False):
    selected_idx = st.selectbox(
        "請選擇要刪除的物件：",
        options=list(view_options.keys()),
        format_func=lambda idx: view_options[idx],
        key="delete_select",
    )

    if st.button("🗑️ 確認刪除此物件"):
      deleted_name = df.loc[selected_idx, "物件名稱"]
      df = df.drop(index=selected_idx).reset_index(drop=True)
      save_data(df)
      st.success(f"已刪除「{deleted_name}」！")
      st.rerun()
