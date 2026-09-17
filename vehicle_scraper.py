# vehicle_scraper.py

import json
import time
import logging
import re
import requests
from pathlib import Path
from bs4 import BeautifulSoup

log = logging.getLogger("载具星数检测")

# 定义缓存目录
CACHE_DIR = Path("./vehicle_cache")


def fetch_and_parse(player_name: str) -> dict:
    """从网络请求并解析载具数据"""
    url = f"https://www.qeqe.uk/bf1/players/{player_name}/vehicles"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }

    try:
        resp = requests.get(url, headers=headers, timeout=10)
        resp.raise_for_status()
        resp.encoding = "utf-8"

        soup = BeautifulSoup(resp.text, "html.parser")
        articles = soup.find_all("article")

        data = {}
        for article in articles:
            name_tag = article.find("h4")
            if not name_tag:
                continue
            name = name_tag.get_text(strip=True)

            stars = 0
            star_label = article.find(lambda tag: tag.name == "div" and tag.get_text(strip=True) == "星数")
            if star_label:
                parent_card = star_label.parent
                val_div = parent_card.find("div", class_=re.compile(r"font-semibold"))
                if val_div:
                    match = re.search(r"(\d+)", val_div.get_text())
                    if match:
                        stars = int(match.group(1))
            data[name] = stars

        return data
    except Exception as e:
        log.error(f"🌐 获取玩家 {player_name} 的载具数据失败: {e}")
        return None


def check_vehicle_star_limit(player_name: str, vehicle_cn_name: str, limit: int) -> tuple[bool, int]:
    """
    检查指定载具是否超星。
    动态缓存策略：根据星数差距和一天两星的速率推算。
    返回: (是否超标: bool, 当前星数: int)
    """
    if limit <= 0:
        return False, 0

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file = CACHE_DIR / f"{player_name}.json"

    now = time.time()
    need_fetch = True
    cached_data = {}

    # 1. 尝试读取本地缓存
    if cache_file.exists():
        try:
            with open(cache_file, "r", encoding="utf-8") as f:
                cached_content = json.load(f)
                last_update = cached_content.get("last_update", 0)
                cached_data = cached_content.get("vehicles", {})

            stars = cached_data.get(vehicle_cn_name, 0)

            # --- 核心动态推算逻辑 ---
            if stars >= limit:
                # 已经超标：给1天的缓存期，避免疯狂发请求，第二天刷新验证是否删档或清零
                days_needed = 1.0
            else:
                # 按照一天两颗星计算需要的时间
                days_needed = (limit - stars) / 2.0

            # 限制范围：最短 1 天，最长 30 天
            safe_days = max(1.0, min(30.0, days_needed))
            cooldown_seconds = safe_days * 24 * 3600

            if now - last_update <= cooldown_seconds:
                need_fetch = False
                log.debug(f"📁 命中动态缓存 (冷却期 {safe_days:.1f}天): {player_name} -> {vehicle_cn_name} ({stars}星)")
                return stars >= limit, stars
            else:
                log.info(f"🔄 玩家 {player_name} 载具缓存已过动态冷却期，准备更新...")
        except Exception as e:
            log.warning(f"⚠️ 读取缓存文件 {cache_file} 失败，将重新请求: {e}")

    # 2. 如果无缓存或已过期，请求网络
    if need_fetch:
        log.info(f"🌐 正在请求并解析玩家 {player_name} 的载具数据...")
        new_data = fetch_and_parse(player_name)

        if new_data is not None:
            # 写入更新后的缓存
            with open(cache_file, "w", encoding="utf-8") as f:
                json.dump({"last_update": now, "vehicles": new_data}, f, ensure_ascii=False, indent=2)

            stars = new_data.get(vehicle_cn_name, 0)
            return stars >= limit, stars
        else:
            # 如果网络请求失败，但本地有过期缓存，降级使用旧缓存
            if cached_data:
                log.warning(f"⚠️ 网络请求失败，降级使用旧缓存判定 {player_name} 的星数")
                stars = cached_data.get(vehicle_cn_name, 0)
                return stars >= limit, stars

    return False, 0
