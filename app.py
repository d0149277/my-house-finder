# --- 區塊 0：一鍵找房連結（八德／大溪／桃園） ---
with st.expander("🔗 一鍵跳轉各大售屋網找房（八德／大溪／桃園）", expanded=True):
  quick_areas = ["八德區", "大溪區", "桃園區"] if expand_taoyuan else ["八德區", "大溪區"]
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

  # 新增：一鍵更新與檢查按鈕
  if st.button("🔄 更新快取並檢查目前網址狀態", use_container_width=True):
    st.cache_data.clear()
    status_msgs = []
    headers = {"User-Agent": "Mozilla/5.0"}
    for site_name, site_url in target_urls.items():
      try:
        r = requests.head(site_url, headers=headers, timeout=5, allow_redirects=True)
        if r.status_code < 400:
          status_msgs.append(f"✅ {site_name} 正常")
        elif r.status_code in (403, 405):
          status_msgs.append(f"🟡 {site_name} 有防爬蟲保護（但手機直接點通常正常）")
        else:
          status_msgs.append(f"⚠️ {site_name} 可能失效（代碼 {r.status_code}）")
      except Exception:
        status_msgs.append(f"⚠️ {site_name} 連線逾時")
    st.info(" ｜ ".join(status_msgs))

  b1, b2, b3, b4, b5 = st.columns(5)
  with b1:
    st.link_button(f"🏠 591 ({selected_quick_area})", target_urls["591"], use_container_width=True)
  with b2:
    st.link_button(f"🏘️ 樂屋網 ({selected_quick_area})", target_urls["樂屋網"], use_container_width=True)
  with b3:
    st.link_button(f"🏡 永慶 ({selected_quick_area})", target_urls["永慶"], use_container_width=True)
  with b4:
    st.link_button(f"🏢 信義 ({selected_quick_area})", target_urls["信義"], use_container_width=True)
  with b5:
    st.link_button("📊 實價登錄", target_urls["實價登錄"], use_container_width=True)
