# -*- coding: utf-8 -*-
"""
编译《罪城档案 · ViceArchive》所需的全中文双语游戏数据字典与品牌图标/横幅素材。
运行方式:
  python build_assets_and_dict.py
"""
import json
import math
import os
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from PIL import Image, ImageDraw, ImageFilter, ImageFont


class _JoaatHelper:
    @staticmethod
    def joaat32_str(s: str) -> int:
        h = 0
        for ch in s.lower().encode("utf-8"):
            h = (h + ch) & 0xFFFFFFFF
            h = (h + ((h << 10) & 0xFFFFFFFF)) & 0xFFFFFFFF
            h ^= h >> 6
        h = (h + ((h << 3) & 0xFFFFFFFF)) & 0xFFFFFFFF
        h ^= h >> 11
        h = (h + ((h << 15) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return h


tool = _JoaatHelper()

ROOT = Path(__file__).resolve().parent
SRC_DIR = ROOT / "src"
DATA_DIR = SRC_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)

SCRATCH_ROOT = Path(os.environ.get("VICE_RPF_EXTRACT_DIR", str(ROOT / "_rpf_extract")))
SCRATCH_CAT = SCRATCH_ROOT / "vicerpf_catalogs"
SCRATCH_META = SCRATCH_ROOT / "rpf_meta" / "data.rpf" / "17c04d5d27d5ae28.zmt.xml"
SCRATCH_CMISSIONS = SCRATCH_ROOT / "common_raw" / "common.rpf" / "70f56a0cbac35f94.xml"
SCRATCH_ZMT_9DB = SCRATCH_ROOT / "story_inv_xml" / "story000.rpf" / "f2ff6f6f5c5564c9.rpf" / "9db3b26141d4e80c.zmt.xml"
SCRATCH_ZMT_A2C = SCRATCH_ROOT / "story_inv_xml" / "story000.rpf" / "ed36eebb771017a2.rpf" / "a2c9cfc80e5f57ee.zmt.xml"
OFFICIAL_CAPS_JSON = DATA_DIR / "gta6_official_caps.json"
WEAPON_TREES_JSON = DATA_DIR / "gta6_weapon_trees.json"
VEH_MODS_JSON = DATA_DIR / "gta6_veh_mods.json"
MENYOO_DIR = Path(os.environ.get("VICE_MENYOO_DIR", str(ROOT / "_menyooStuff")))
VEH_CATALOG = Path(os.environ.get("VICE_VEH_CATALOG", str(ROOT / "_rpf_extract" / "gta6_vehicle_catalog.json")))


# ===========================================================================
# 1. 中文分类与高频术语精译表 (补充 Menyoo zh-CN.json)
# ===========================================================================
ITEM_CAT_ZH = {
    "Ammo Packs": "弹药补给",
    "Valuables & Cash": "现金与贵重品",
    "Valuables & Tech": "贵重品与数据载体",
    "Medical & Buffs": "医疗与增益",
    "Food & Snacks": "食品与零食",
    "Drinks & Energy": "饮品与能量",
    "Alcohol": "酒类饮品",
    "Drugs & Smokes": "烟草与消耗品",
    "Drugs & Narcotics": "违禁品与药剂",
    "Contraband & Supplies": "违禁物资与工业品",
    "Tools & Gear": "工具与战术装备",
    "Tools & Heist Gear": "抢劫工具与战术装备",
    "Throwables & Gear": "投掷物与战术器材",
    "Bags & Containers": "背包与容器具",
    "Fishing Lures": "路亚鱼饵与渔具",
    "Keys & Access": "钥匙与门禁",
    "Collectibles": "收藏与纪念品",
    "Documents & Collectibles": "文献与会员凭证",
    "Crafting & Loot": "战利品与材料",
    "Fishing & Hunting": "渔猎用品",
    "Documents & Media": "文件与记录",
}

LOC_CAT_ZH = {
    "Safehouses & Motels": "安全屋与旅馆",
    "Safehouses": "安全屋与住所",
    "Gyms & Fitness": "健身房与训练场",
    "Customs & Mod Shops": "改车行与改装工坊",
    "Customs & Garages": "改车行与车库",
    "Vehicle Fences & Chop Shops": "销赃车行与拆车厂",
    "Gun Stores & Ranges": "武器店与射击靶场",
    "Gun Shops & Ranges": "武器店与靶场",
    "Nightlife & Strip Clubs": "夜店与娱乐俱乐部",
    "Clubs & Nightlife": "夜店与娱乐场所",
    "Scenic Views & Rooftops": "观景台与摩天楼顶",
    "Airports & Aviation": "机场与航空设施",
    "Airports & Helipads": "机场与停机坪",
    "Military & Law Enforcement": "军事基地与执法机构",
    "Islands & Yachts": "离岸岛屿与豪华游艇",
    "Landmarks & Secrets": "城市地标与隐藏秘境",
    "Beaches & Piers": "海滩与码头",
    "Vice City Landmarks": "罪恶城地标",
}

STAT_CAT_ZH = {
    "criminal": "犯罪与抢劫",
    "fitness": "健身与体能",
    "relationship": "同伴与社交",
    "combat": "战斗与击杀",
    "weapons": "武器熟练",
    "vehicles": "载具与驾驶",
    "other": "综合生涯记录",
}

SLOT_ZH = {
    "hair": "发型",
    "haircolor": "发色",
    "hats": "帽子",
    "hatband": "帽带",
    "shades": "墨镜与眼镜",
    "eyewear": "眼镜",
    "masks": "面罩与头巾",
    "neckwear": "颈饰与项链",
    "jackets": "夹克与外套",
    "tshirts": "T恤",
    "tanktops": "背心与吊带",
    "shirts": "衬衫与上衣",
    "sweatshirts": "卫衣与帽衫",
    "tops": "上装",
    "dresses": "连衣裙与连体衣",
    "pants": "长裤",
    "shorts": "短裤",
    "skirts": "裙装",
    "shoes": "鞋靴",
    "socks": "袜子",
    "watches": "手表",
    "bracelets": "手链与护腕",
    "earrings": "耳环与耳饰",
    "gloves": "手套",
    "bags": "背包与挎包",
    "belts": "腰带与枪套",
    "underwear": "内衣与泳装",
    "armor": "防弹护甲",
    "badges": "徽章与挂饰",
}

WEAPON_CLASS_ZH = {
    "Handguns": "手枪与左轮",
    "Assault Rifles": "突击步枪",
    "Submachine Guns": "冲锋枪",
    "Shotguns": "霰弹枪",
    "Sniper Rifles": "狙击步枪",
    "Light Machine Guns": "轻机枪",
    "Heavy Weapons": "重型武器",
    "Thrown": "投掷武器",
    "Melee": "近战与冷兵器",
    "Special": "特殊装备与工具",
}

ITEM_NAME_ZH = {
    "Cash": "现金（美金）",
    "Cash (#2)": "现金钱包（美金）",
    "Pistol Ammo": "手枪弹药",
    "Revolver Ammo": "左轮手枪弹药",
    "SMG Ammo": "冲锋枪弹药",
    "Assault Rifle Ammo": "突击步枪弹药",
    "Tactical Rifle Ammo": "战术步枪弹药",
    "Shotgun Ammo": "霰弹枪弹药",
    "Sniper Rifle Ammo": "狙击步枪弹药",
    "Small Game Rifle Ammo": "小型猎枪弹药",
    "Speargun Ammo": "鱼叉枪弹药",
    "Heavy Rifle Ammo": "重型步枪弹药",
    "LMG Ammo": "轻机枪弹药",
    "Rocket Ammo": "火箭筒弹药",
    "Grenade Launcher Ammo": "榴弹发射器弹药",
    "Adrenaline": "肾上腺素针",
    "Painkillers": "止痛药",
    "First Aid Kit": "急救医疗包",
    "Bandages": "止血绷带",
    "Body Armor": "防弹衣内衬",
    "Heavy Armor": "重型防弹插板",
    "Rainé Water": "Rainé 矿泉水",
    "Sprunk Soda": "Sprunk 汽水",
    "Sprunk Fuel Soda": "Sprunk 能量汽水",
    "eCola Soda": "eCola 可乐",
    "Blitz Green Smoothie": "Blitz 鲜绿果昔",
    "Candybox Milk Chocolate": "Candybox 牛奶巧克力",
    "Fuel Tank Protein Bar": "Fuel Tank 蛋白棒",
    "Throb Protein Bar": "Throb 能量蛋白棒",
    "Meteorite Bar": "Meteorite 巧克力棒",
    "Bocadillos Chips": "Bocadillos 薯片",
    "Flaming O's Chili Chips": "Flaming O's 火辣薯圈",
    "Quads Chips": "Quads 香脆薯片",
    "Apple": "新鲜苹果",
    "Barracho Beer": "Barracho 啤酒",
    "Pißwasser Pilsner": "Pißwasser 皮尔森啤酒",
    "Cigarettes": "香烟",
    "Macizo Cigar": "Macizo 雪茄",
    "Driip Vape": "Driip 电子烟",
    "Zombix": "Zombix 提神糖",
    "Weed": "草本卷烟袋",
    "Coke Baggie": "高纯粉末袋",
    "Crystal": "蓝晶袋",
    "Lockpick": "开锁工具",
    "Slim Jim": "车门撬尺",
    "Bolt Cutters": "断线钳",
    "Zip Ties": "战术扎带",
    "Binoculars": "望远镜",
    "Flashlight": "强光手电筒",
    "Fishing Rod": "钓鱼竿",
    # 补齐剩余弹药、投掷物、医疗、抢劫工具与鱼饵全中文名称
    "Coil Shocker Charge": "电击枪充能弹",
    "Flare Gun Ammo": "信号枪弹药",
    "Homing Launcher Ammo": "制导火箭筒弹药",
    "Machine Gun Ammo": "机枪弹药",
    "RPG Ammo": "RPG 火箭弹",
    "Rubber Assault Rifle Ammo": "橡胶突击步枪弹药",
    "Rubber Pistol Ammo": "橡胶手枪弹药",
    "Sniper Rifle Non-Lethal Ammo": "非致命狙击步枪弹药",
    "Flash Grenade": "闪光震撼弹",
    "Frag Grenade": "破片手榴弹",
    "Molotov": "燃烧瓶",
    "Sticky Bomb": "黏弹",
    "Golf Ball": "高尔夫球",
    "Tennis Ball": "网球",
    "Ammo Pack": "便携弹药包",
    "Explosives Pack": "便携炸药包",
    "Trauma Kit": "创伤急救箱",
    "Pure Manifestick": "纯净能量吸入棒",
    "Vitality Manifestick": "活力能量吸入棒",
    "Veterinary Pills": "兽用止痛药片",
    "CBD Soda": "草本舒缓苏打",
    "Cigar": "古巴雪茄",
    "Cigarette": "单支香烟",
    "Joint": "手工卷烟",
    "Vape": "便携电子烟",
    "Advanced Jammer": "高级信号干扰器",
    "Cable Tie": "束线扎带",
    "Cut-Off Tool": "高速切割机",
    "Dye Pack Jammer": "防盗染色包干扰器",
    "Flash Drive": "加密 U 盘",
    "Key Cloner": "车钥匙克隆器",
    "Parachute": "战术降落伞",
    "Plate Changer": "车牌翻转换号器",
    "Police Scanner": "警用频道扫描仪",
    "Prybar": "重型撬棍",
    "Relay Box": "无线中继破解盒",
    "Screwdriver": "一字螺丝刀",
    "Snap Gun": "快速弹片开锁枪",
    "Tracker Jammer": "GPS 追踪干扰器",
    "Candy Cane Lure": "拐杖糖纹路亚饵",
    "Large Saltwater Lure": "大型海水路亚饵",
    "Medium Freshwater Lure": "中型淡水路亚饵",
    "Medium Saltwater Lure": "中型海水路亚饵",
    "Small Freshwater Lure": "小型淡水路亚饵",
    "Small Saltwater Lure": "小型海水路亚饵",
    "Blitz Berry Smoothie": "Blitz 莓果果昔",
    "Energy Drink": "功能能量饮料",
    "Fizzazz Soda": "Fizzazz 气泡汽水",
    "Mr Enigma Soda": "Mr Enigma 神秘汽水",
    "Soda": "罐装汽水",
    "Soda Bottle": "瓶装汽水",
    "Water": "瓶装饮用水",
    "Candy Bar": "夹心糖果棒",
    "Cheese Pasta": "芝士意面",
    "Chips": "袋装薯片",
    "Chocolate": "黑巧克力块",
    "Fruit": "混合鲜果",
    "Glazed Donut": "糖霜甜甜圈",
    "Granola Bar": "燕麦谷物棒",
    "Hot Dog": "美式热狗",
    "Mac and Cheese": "芝士通心粉",
    "Protein Bar": "高蛋白能量棒",
    "Pet Snack": "宠物零食",
    "Pet Snacks x10": "宠物零食大礼包 (x10)",
    "Beer": "瓶装啤酒",
    "Macbeth Whiskey": "Macbeth 威士忌",
    "La Nuit Étoilée Champagne": "星夜特酿香槟",
    "Ajax Gym membership": "Ajax 健身房会员卡",
    "Dynamix Fitness membership": "Dynamix 健身会员卡",
    "Grand Majestic Gym membership": "大都会健身房会员卡",
    "Venus Fitness membership": "维纳斯健身会员卡",
    "Vice Seven Gym membership": "罪城七号健身房会员卡",
}

CONTAINER_FOLDER_ZH = {
    # 24 个官方 CURRENCY_CASH 叶槽位 (story000.rpf/9db3b26141d4e80c.zmt)
    0xF8248DC6: "随身钱包/零钱/基础保险箱叶槽 (原版上限 $20,000)",
    0x5EB6DF7C: "小额支票扩展叶槽 (原版上限 $10,000)",
    0x5A709045: "支票第 0 阶叶槽 (原版上限 $5,000)",
    0x006854CF: "BuckMe 支票第 1 阶叶槽 (原版上限 $15,000)",
    0x81CC2559: "BuckMe 支票第 2 阶叶槽 (原版上限 $85,000)",
    0x3F3827B5: "BuckMe 支票扩展叶槽 (原版上限 $100,000)",
    0x9E5F7B71: "BuckMe 支票第 3 阶叶槽 (原版上限 $400,000)",
    0x33AFF5CF: "BuckMe 支票第 4 阶叶槽 (原版上限 $1,500,000)",
    0x937A1270: "手机银行储蓄第 1 阶叶槽 (原版上限 $5,000)",
    0x788D0627: "手机银行储蓄第 2 阶叶槽 (原版上限 $95,000)",
    0xA4373F43: "手机银行储蓄第 3 阶叶槽 (原版上限 $400,000)",
    0x8D339A67: "手机银行储蓄第 4 阶叶槽 (原版上限 $500,000)",
    0x3AFC3978: "手机银行储蓄第 5 阶叶槽 (原版上限 $1,000,000)",
    0x294D4374: "安全屋保险箱中号叶槽 (原版上限 $30,000)",
    0x45E7F673: "藏匿袋中号现金叶槽 (原版上限 $45,000)",
    0x9DB6EA77: "安全屋保险箱大号叶槽 (原版上限 $50,000)",
    0xDB7E8E1C: "大型藏匿袋现金叶槽 (原版上限 $100,000)",
    0xBF05C3C8: "高级安全屋金库叶槽 (原版上限 $450,000)",
    0x5CCC9F66: "重型金库袋现金叶槽 (原版上限 $1,500,000)",
    0x153116CE: "特大金库袋现金叶槽 (原版上限 $4,000,000)",
    0x3CFF7C31: "顶级金库袋现金叶槽 (原版上限 $5,000,000)",
    0xCE548CF5: "通用弹性金库货币槽 (SLOTID_CURRENCY)",
    0x8CB0EE3F: "支票弹性结算槽 (0x8CB0EE3F)",
    0x89B0CC4E: "特殊剧情货币槽 (0x89B0CC4E)",
    # 金融与背包/衣柜/军械挂载槽
    0xC83AE766: "金融与银行根槽 (SLOTID_BANKS)",
    0x58DD14DA: "金融阶位子容器槽 (0x58DD14DA)",
    0x7802A00F: "安全屋保险箱根槽 (0x7802A00F)",
    0xB0117842: "随身弹药袋",
    0xDFB35A06: "随身消耗品口袋",
    0xD140C7B7: "安全屋食品冰箱储物格",
    0xE2F17C38: "藏匿袋主储物格",
    0xD7E2D44A: "随身大型背包格",
    0x086F81E5: "随身酒水便携格",
    0xB0B67F6B: "证件与会员卡夹",
    0x7A78C04D: "随身武器轮盘",
    0xB0D77466: "个人载具后备箱枪袋",
    0x1D2757A5: "安全屋武器柜",
    0xC4DE1C03: "随身战术工具栏",
    576059957: "露西亚个人车库",
    134948307: "杰森个人车库",
    0x2D09B655: "基础衣柜收纳",
    0x025DD593: "衣柜 · 上装区",
    0x022BD537: "衣柜 · 外套夹克区",
    0x106D71BA: "衣柜 · 卫衣区",
    0x7B3AF719: "衣柜 · 裤装与短裤区",
    0x85FC2386: "衣柜 · 鞋靴区",
    0xA037E99F: "衣柜 · 帽饰区",
    0x671DF70D: "衣柜 · 眼镜墨镜区",
    0x31EF8D0C: "衣柜 · 面罩头巾区",
    0x01ADD2EE: "衣柜 · 手表腕饰区",
}

FINANCIAL_SCHEMA = {
    "safeSlotHardCap": 25_000_000,
    "savingsTiers": [
        {"tier": 1, "container": 0xCFEFDCF1, "slot": 0x937A1270, "cap": 5_000, "cumCap": 5_000, "name": "第 1 阶基础储蓄 ($5,000)"},
        {"tier": 2, "container": 0xB84A2DA6, "slot": 0x788D0627, "cap": 95_000, "cumCap": 100_000, "name": "第 2 阶进阶储蓄 (+$95,000 → 累计 $100,000)"},
        {"tier": 3, "container": 0xA61B8949, "slot": 0xA4373F43, "cap": 400_000, "cumCap": 500_000, "name": "第 3 阶白银储蓄 (+$400,000 → 累计 $500,000)"},
        {"tier": 4, "container": 0x6AB81283, "slot": 0x8D339A67, "cap": 500_000, "cumCap": 1_000_000, "name": "第 4 阶黄金储蓄 (+$500,000 → 累计 $1,000,000)"},
        {"tier": 5, "container": 0x88E64EDF, "slot": 0x3AFC3978, "cap": 1_000_000, "cumCap": 2_000_000, "name": "第 5 阶黑卡满级储蓄 (+$1,000,000 → 累计 $2,000,000)"},
    ],
    "checkingTiers": [
        {"tier": 1, "container": 0x26457C8E, "slot": 0x006854CF, "cap": 15_000, "cumCap": 15_000, "name": "第 1 阶基础支票 ($15,000)"},
        {"tier": 2, "container": 0x33894998, "slot": 0x81CC2559, "cap": 85_000, "cumCap": 100_000, "name": "第 2 阶进阶支票 (+$85,000 → 累计 $100,000)"},
        {"tier": 3, "container": 0x00FC0216, "slot": 0x9E5F7B71, "cap": 400_000, "cumCap": 500_000, "name": "第 3 阶商业支票 (+$400,000 → 累计 $500,000)"},
        {"tier": 4, "container": 0xDB44180C, "slot": 0x33AFF5CF, "cap": 1_500_000, "cumCap": 2_000_000, "name": "第 4 阶尊享支票 (+$1,500,000 → 累计 $2,000,000)"},
        {"tier": 5, "container": 0xD087F6E2, "slot": 0x5A709045, "cap": 5_000, "cumCap": 2_005_000, "name": "附加透支支票槽 (+$5,000 → 累计 $2,005,000)"},
    ],
}

# 37 项 Code[30] RPG 属性槽位中文映射 (结合主程序 0x018af5e0 / Menyoo attr_id 与跨存档实测镜像联动规则)
RPG_ATTRIBUTES_META = [
    {"idx": 0, "name": "最大生命等级", "en": "Max Health", "group": "核心体能", "max": 100, "verified": True, "desc": "对应单人生命上限（每点 = 2.0 HP，满级 100 对应 200 HP）"},
    {"idx": 1, "name": "最大体力等级", "en": "Max Stamina", "group": "核心体能", "max": 100, "verified": True, "desc": "冲刺、游泳与近战耐力池容量上限"},
    {"idx": 2, "name": "肺活量与潜水屏息", "en": "Lung Capacity", "group": "核心体能", "max": 100, "verified": True, "desc": "水下潜泳屏息持续时长"},
    {"idx": 3, "name": "专注与特殊能力上限", "en": "Focus / Special", "group": "核心体能", "max": 100, "verified": True, "desc": "角色战术专注与特殊技能槽上限"},
    {"idx": 4, "name": "饥饿代谢抗性", "en": "Hunger Resilience", "group": "代谢与恢复", "max": 100, "verified": False, "desc": "日常体力与饱腹衰减抗性"},
    {"idx": 5, "name": "疲劳恢复速率", "en": "Fatigue Recovery", "group": "代谢与恢复", "max": 100, "verified": False, "desc": "休息后精力恢复效率"},
    {"idx": 6, "name": "伤势自愈速率", "en": "Wound Recovery", "group": "代谢与恢复", "max": 100, "verified": False, "desc": "掩体脱离战斗后的生命回充倍率"},
    {"idx": 7, "name": "酒精与药剂耐受", "en": "Toxin Tolerance", "group": "代谢与恢复", "max": 100, "verified": False, "desc": "饮酒与消耗品眩晕抗性"},
    {"idx": 8, "name": "肾上腺素持续", "en": "Adrenaline Duration", "group": "战斗专精", "max": 100, "verified": False, "desc": "低血量战斗亢奋维持时间"},
    {"idx": 9, "name": "射击稳定性", "en": "Shooting Stability", "group": "战斗专精", "max": 100, "verified": True, "desc": "连发后坐力抑制与准星回正"},
    {"idx": 10, "name": "换弹与持枪熟练", "en": "Weapon Handling", "group": "战斗专精", "max": 100, "verified": True, "desc": "枪械换弹、切枪与举枪瞄准速度"},
    {"idx": 11, "name": "盲射与腰射精度", "en": "Hip-Fire Accuracy", "group": "战斗专精", "max": 100, "verified": False, "desc": "掩体盲射与移动腰射散布控制"},
    {"idx": 12, "name": "屏息狙击控制", "en": "Sniper Breath Control", "group": "战斗专精", "max": 100, "verified": False, "desc": "高倍镜瞄准晃动抑制"},
    {"idx": 13, "name": "陆地驾驶操控", "en": "Driving Control", "group": "载具驾驶", "max": 100, "verified": True, "desc": "高速过弯抓地与滞空姿态控制"},
    {"idx": 14, "name": "飞行器操控熟练", "en": "Flying Skill", "group": "载具驾驶", "max": 100, "verified": True, "desc": "直升机与固定翼气流颠簸抑制"},
    {"idx": 15, "name": "船艇与水上摩托熟练", "en": "Boating Skill", "group": "载具驾驶", "max": 100, "verified": True, "desc": "浪涌转向稳定性与冲浪控制"},
    {"idx": 16, "name": "高速碰撞减伤", "en": "Crash Mitigation", "group": "载具驾驶", "max": 100, "verified": False, "desc": "撞车与翻滚时的乘员伤害减免"},
    {"idx": 17, "name": "撬锁与盗车熟练", "en": "Hotwire & Lockpick", "group": "潜行与街头", "max": 100, "verified": True, "desc": "无钥匙短接启动与门锁破拆效率"},
    {"idx": 18, "name": "搜刮与快速取物", "en": "Looting & Robbing", "group": "潜行与街头", "max": 100, "verified": False, "desc": "收银机、保险柜与目标搜刮速度"},
    {"idx": 19, "name": "力量（健身 / 近战）", "en": "Strength", "group": "核心体能", "max": 100, "verified": True, "desc": "近战重击伤害、攀爬与擒抱压制（attr_id 19）"},
    {"idx": 20, "name": "毅力（抗打击韧性）", "en": "Grit / Toughness", "group": "核心体能", "max": 100, "verified": True, "desc": "受击硬直抗性与倒地存活时间（attr_id 20）"},
    {"idx": 21, "name": "本能（瞄准 / 反应）", "en": "Instinct / Reflex", "group": "核心体能", "max": 100, "verified": True, "desc": "危险感知与快速锁定反应（attr_id 21）"},
    {"idx": 22, "name": "潜行脚步消音", "en": "Stealth Movement", "group": "潜行与街头", "max": 100, "verified": False, "desc": "蹲伏移动噪声半径缩减"},
    {"idx": 23, "name": "街头威慑与控制", "en": "Intimidation", "group": "潜行与街头", "max": 100, "verified": True, "desc": "抢劫控制人群顺从度与阻吓成功率"},
    {"idx": 24, "name": "黑市销赃议价", "en": "Barter & Fence", "group": "潜行与街头", "max": 100, "verified": True, "desc": "销赃车行与黑市交易基础系数"},
    {"idx": 25, "name": "生命核心充盈度 (%)", "en": "Health Core %", "group": "核心体能", "max": 100, "verified": True, "desc": "当前生命内芯储备百分比"},
    {"idx": 26, "name": "体力核心充盈度 (%)", "en": "Stamina Core %", "group": "核心体能", "max": 100, "verified": True, "desc": "当前体力内芯储备百分比"},
    {"idx": 27, "name": "专注核心充盈度 (%)", "en": "Focus Core %", "group": "核心体能", "max": 100, "verified": True, "desc": "当前专注内芯储备百分比"},
    {"idx": 28, "name": "体型代谢阶段", "en": "Metabolism Stage", "group": "代谢与恢复", "max": 10, "verified": True, "desc": "角色体型代谢循环档位 (1 ~ 10)"},
    {"idx": 29, "name": "敏捷与翻越机动", "en": "Agility", "group": "代谢与恢复", "max": 100, "verified": True, "desc": "翻越掩体、滑铲与转身速度"},
    {"idx": 30, "name": "最大生命等级镜像", "en": "Base Max Health Mirror", "group": "引擎联动槽", "max": 100, "verified": True, "isMirror": True, "mirrorOf": 0, "desc": "引擎自动同步槽位 #0"},
    {"idx": 31, "name": "最大体力等级镜像", "en": "Base Max Stamina Mirror", "group": "引擎联动槽", "max": 100, "verified": True, "isMirror": True, "mirrorOf": 1, "desc": "引擎自动同步槽位 #1"},
    {"idx": 32, "name": "肺活量等级镜像", "en": "Base Lung Mirror", "group": "引擎联动槽", "max": 100, "verified": True, "isMirror": True, "mirrorOf": 2, "desc": "引擎自动同步槽位 #2"},
    {"idx": 33, "name": "专注上限等级镜像", "en": "Base Max Focus Mirror", "group": "引擎联动槽", "max": 100, "verified": True, "isMirror": True, "mirrorOf": 3, "desc": "引擎自动同步槽位 #3"},
    {"idx": 34, "name": "双主角协同默契", "en": "Partner Synergy", "group": "战斗专精", "max": 10, "verified": True, "desc": "露西亚与杰森同行掩护与配合等级 (1 ~ 10)"},
    {"idx": 35, "name": "热带环境适应度", "en": "Environment Adapt", "group": "代谢与恢复", "max": 100, "verified": True, "desc": "高温湿热与沼泽环境耐受力"},
    {"idx": 36, "name": "疲劳与黑眼圈累计", "en": "Fatigue Under-Eye", "group": "代谢与恢复", "max": 100, "verified": True, "desc": "0 为精神饱满无黑眼圈，数值越高越疲惫"},
]

# Code[02].$0xd0186cd3 官方四季循环哈希 (由主程序 0x2880cb0 / 0x2370890 逆向证实)
SEASON_PRESETS = [
    {"hash": 0x6A4FDBC9, "hex": "0x6a4fdbc9", "id": "SPRING", "name": "春季 · 暖风花期 (Spring)"},
    {"hash": 0x91F6D955, "hex": "0x91f6d955", "id": "SUMMER", "name": "夏季 · 热带盛夏 (Summer)"},
    {"hash": 0x6C51F409, "hex": "0x6c51f409", "id": "AUTUMN", "name": "秋季 · 飓风季前夕 (Autumn)"},
    {"hash": 0x3EAC282A, "hex": "0x3eac282a", "id": "WINTER", "name": "冬季 · 海岸旱季 (Winter)"},
]

# Code[02].$0xab38329c 官方天气覆写表 (提取自 common.rpf/d6a66c3b46cea0df.xml <WeatherTypes>，0 = 自然动态演化)
WEATHER_PRESETS = [
    {"hash": 0, "hex": "0x00000000", "id": "DYNAMIC_AUTO", "name": "动态自然演化（跟随季节与区域天气循环）"},
    {"hash": tool.joaat32_str("HIGHPRESSURE"), "hex": f"0x{tool.joaat32_str('HIGHPRESSURE'):08x}", "id": "HIGHPRESSURE", "name": "高压万里无云 (High Pressure)"},
    {"hash": tool.joaat32_str("SUNNY"), "hex": f"0x{tool.joaat32_str('SUNNY'):08x}", "id": "SUNNY", "name": "罪恶城艳阳晴空 (Sunny)"},
    {"hash": tool.joaat32_str("AM_Clear"), "hex": f"0x{tool.joaat32_str('AM_Clear'):08x}", "id": "AM_Clear", "name": "清朗通透夜空/晴日 (AM Clear)"},
    {"hash": tool.joaat32_str("AM_Scattered_Clouds"), "hex": f"0x{tool.joaat32_str('AM_Scattered_Clouds'):08x}", "id": "AM_Scattered_Clouds", "name": "海岸零星散云 (Scattered Clouds)"},
    {"hash": tool.joaat32_str("CLOUDS"), "hex": f"0x{tool.joaat32_str('CLOUDS'):08x}", "id": "CLOUDS", "name": "多云海风 (Clouds)"},
    {"hash": tool.joaat32_str("AM_Mixed"), "hex": f"0x{tool.joaat32_str('AM_Mixed'):08x}", "id": "AM_Mixed", "name": "晴云交错 (AM Mixed)"},
    {"hash": tool.joaat32_str("OVERCAST"), "hex": f"0x{tool.joaat32_str('OVERCAST'):08x}", "id": "OVERCAST", "name": "阴云密布 (Overcast)"},
    {"hash": tool.joaat32_str("OVERCASTDARK"), "hex": f"0x{tool.joaat32_str('OVERCASTDARK'):08x}", "id": "OVERCASTDARK", "name": "风暴前乌云压境 (Overcast Dark)"},
    {"hash": tool.joaat32_str("MISTY"), "hex": f"0x{tool.joaat32_str('MISTY'):08x}", "id": "MISTY", "name": "大沼泽薄雾轻霭 (Misty)"},
    {"hash": tool.joaat32_str("FOG"), "hex": f"0x{tool.joaat32_str('FOG'):08x}", "id": "FOG", "name": "海滨晨间浓雾 (Fog)"},
    {"hash": tool.joaat32_str("AM_Seafog"), "hex": f"0x{tool.joaat32_str('AM_Seafog'):08x}", "id": "AM_Seafog", "name": "礁岛群远洋海雾 (Sea Fog)"},
    {"hash": tool.joaat32_str("AM_Haze"), "hex": f"0x{tool.joaat32_str('AM_Haze'):08x}", "id": "AM_Haze", "name": "热带海岸暖霾 (Tropical Haze)"},
    {"hash": tool.joaat32_str("DRIZZLE"), "hex": f"0x{tool.joaat32_str('DRIZZLE'):08x}", "id": "DRIZZLE", "name": "毛毛细雨 (Drizzle)"},
    {"hash": tool.joaat32_str("SHOWER"), "hex": f"0x{tool.joaat32_str('SHOWER'):08x}", "id": "SHOWER", "name": "热带午后阵雨 (Shower)"},
    {"hash": tool.joaat32_str("RAIN"), "hex": f"0x{tool.joaat32_str('RAIN'):08x}", "id": "RAIN", "name": "持续中雨 (Rain)"},
    {"hash": tool.joaat32_str("AM_HeavyRain"), "hex": f"0x{tool.joaat32_str('AM_HeavyRain'):08x}", "id": "AM_HeavyRain", "name": "倾盆暴雨 (Heavy Rain)"},
    {"hash": tool.joaat32_str("THUNDER"), "hex": f"0x{tool.joaat32_str('THUNDER'):08x}", "id": "THUNDER", "name": "闷雷阴雨 (Thunder)"},
    {"hash": tool.joaat32_str("THUNDERSTORM"), "hex": f"0x{tool.joaat32_str('THUNDERSTORM'):08x}", "id": "THUNDERSTORM", "name": "强雷暴闪电 (Thunderstorm)"},
    {"hash": tool.joaat32_str("AM_Tropical_Storm"), "hex": f"0x{tool.joaat32_str('AM_Tropical_Storm'):08x}", "id": "AM_Tropical_Storm", "name": "热带风暴过境 (Tropical Storm)"},
    {"hash": tool.joaat32_str("HURRICANE"), "hex": f"0x{tool.joaat32_str('HURRICANE'):08x}", "id": "HURRICANE", "name": "雷奥奈达超级飓风 (Hurricane)"},
]

# 提取自 common.rpf/27f02fe5c7cbaa25.xml (<CEnergyConfigInfos>) 与 243c2a3780ba068a.xml (<CPedArmourMetaData>)
VITALS_SCHEMA = {
    "healthMin": 100.0,
    "healthStandardMax": 200.0,   # 25.0 + 24.5 + 150.5 = 200.0 (对应 Max Health 100 * 2.0)
    "healthBuffedMax": 250.0,     # +50.0 ENERGY_TYPE_HEALTH_BUFFED
    "armorMin": 0.0,
    "armorStandardVest": 100.0,
    "armorMax": 150.0,            # STANDARD_PLAYER_TORSO = 150.0
    "garageMaxSlots": 20,         # story000.rpf/9db3b26141d4e80c.zmt _0x8EA5D8A6 n="20"
}

ATTACHMENT_SLOT_ZH = {
    0x8FC3C407: "核心机匣总成",
    0x741525AB: "枪管组件",
    0xADD6759E: "弹匣供弹具",
    0x155872EB: "握把与枪托",
    0xE5120B4E: "机械瞄具 / 光学镜",
    0xFCD39FE0: "枪口制退 / 消音器",
    0x747EB7EB: "导轨战术挂件",
    0xD819B52F: "表面材质涂装",
    0x39A25E94: "扳机与内部机件",
    0x71213E59: "近战柄部组件",
    0x97A0769E: "渔具线轮组件",
}

TATTOO_ZONE_ZH = {
    "Arms & Hands": "手臂与手腕",
    "Torso & Chest": "胸腹与躯干",
    "Back & Shoulders": "背部与肩颈",
    "Legs & Feet": "腿部与脚踝",
    "Head & Neck": "头颈与面部",
    "Other": "其他部位",
}

BLOCK_DESCRIPTIONS = {
    "Code:0": "存档全局版本与引擎时间戳",
    "Code:1": "流式世界区块与场景状态表",
    "Code:2": "世界时钟、日历、四季循环与天气覆写 (CClockWeatherSave)",
    "Code:3": "全角色库存总表：五大金融账户、武器配件树、弹药、衣柜与个人载具 (CSavegameInvV2)",
    "Code:4": "露西亚商店商品、服饰与纹身目录解锁标记表 (1,624 项)",
    "Code:5": "杰森商店商品、服饰与纹身目录解锁标记表 (1,453 项)",
    "Code:6": "扩展商店目录解锁标记组 2",
    "Code:7": "扩展商店目录解锁标记组 3",
    "Code:8": "通缉与治安豁免区记录",
    "Code:9": "动态路障与封锁区状态",
    "Code:10": "当前操控主角、三维世界坐标、生命值与防弹护甲 (CPlayerPedSave)",
    "Code:11": "摄像机与视角状态参数",
    "Code:12": "世界持久化角色与同伴实体姿态表 (232 项)",
    "Code:13": "过场与无缝切换开关",
    "Code:14": "23 频道车载广播电台音轨与播放进度持久化表 (CAudioRadioSave)",
    "Code:15": "门禁与室内开关覆写",
    "Code:16": "持久化载具二进制改装件数组 (0x2A)、8 位车牌与 RVA 0x007e0400 CRC 库 (CSavedVehicles)",
    "Code:17": "车库门禁与扣押场队列",
    "Code:18": "全局游戏难度、辅助瞄准与偏好设置",
    "Code:19": "音频混音与环境声场持久化状态",
    "Code:20": "全局世界阶段与剧情分支布尔树 (11 组)",
    "Code:21": "世界随机遭遇与陌生人事件冷却表 (1,609 项)",
    "Code:22": "雷奥奈达 26 分区动态气象站与时钟镜像表",
    "Code:23": "挑战勋章与成就里程碑状态 (78 项)",
    "Code:24": "照片相册与社交媒体缓存索引",
    "Code:25": "五类犯罪通缉档案与前科记录表",
    "Code:26": "19 位核心剧情角色与同伴状态归属表（杰森/露西亚/布莱恩/唐尼等）",
    "Code:27": "商店库存刷新与折扣冷却表 (167 项)",
    "Code:28": "全局持久化解锁管理器：BuckMe 银行、改车工坊与系统权限 (CUnlockManager)",
    "Code:29": "全图鉴发现物、野生动物、藏宝点与收集品记录表 (CPlayerDiscoverables)",
    "Code:30": "露西亚与杰森 37 项持久化 RPG 属性等级与体重偏移",
    "Code:31": "手机通讯录联系人解锁、通话时间戳与伙伴好感度",
    "Code:32": "服装店与理发店目录解锁批次",
    "Code:33": "雷奥奈达八大辖区警方与帮派态势热度计数器",
    "Code:34": "全局键值配置计数器",
    "Code:35": "商业资产收益与金融流水明细",
    "Code:36": "全游戏三维稀疏生涯统计总表 (23,000+ 项记录 · CStatsSaveStructure)",
    "Code:37": "双主角 31 穿戴槽、9 项体型代谢、纹身与预设穿搭套装库 (CProtagonistAppearance)",
    "Script:0": "主线持久化控制器 (main_persistent)",
    "Script:4": "双主角切换、手机应用与剧情状态机",
    "Script:5": "全局脚本持久化变量大数组 (5,280 槽位)",
    "Script:12": "双主角关系、资金分账与任务奖励队列",
    "Script:14": "角色随身快捷装备与衣物绑定脚本",
    "Script:15": "露西亚与杰森日常作息、疲劳与日程状态",
    "Script:16": "个人载具世界激活追踪、最近未登记驾驶车辆与停放坐标表",
    "Script:27": "主线与支线章节任务流转完成状态表 (59+ 已触发章节任务记录)",
}


def build_dictionary():
    nj = json.loads((MENYOO_DIR / "names.json").read_text(encoding="utf-8"))
    zh_strings = json.loads((MENYOO_DIR / "languages" / "zh-CN.json").read_text(encoding="utf-8"))["strings"]
    wdetails_raw = json.loads((MENYOO_DIR / "Cards" / "weapon-details.json").read_text(encoding="utf-8"))["weapons"]
    veh_cat = json.loads(VEH_CATALOG.read_text(encoding="utf-8"))
    shop_cat = json.loads((SCRATCH_CAT / "shopitem.json").read_text(encoding="utf-8")) if (SCRATCH_CAT / "shopitem.json").exists() else []

    def tr(en_text: str) -> str:
        if not en_text:
            return ""
        if en_text in ITEM_NAME_ZH:
            return ITEM_NAME_ZH[en_text]
        if en_text in zh_strings:
            return zh_strings[en_text]
        return en_text

    def canonical_card_keys(texts):
        keys = []
        for t in texts:
            if not t:
                continue
            toks = sorted(re.findall(r"[a-z0-9]+", t.lower()))
            if toks:
                keys.append("_".join(toks))
        return keys

    def load_card_index(sub_folder: str) -> dict[str, str]:
        cdir = MENYOO_DIR / "Cards" / sub_folder
        idx_file = cdir / "index.txt"
        mapping = {}
        if idx_file.is_file():
            for ln in idx_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                if "=" in ln:
                    k, fn = ln.strip().split("=", 1)
                    if (cdir / fn).is_file():
                        mapping[k.strip().lower()] = fn.strip()
        return mapping

    veh_card_idx = load_card_index("vehicles")
    weap_card_idx = load_card_index("weapons")
    weap_cards_dir = MENYOO_DIR / "Cards" / "weapons"

    # 1. Vehicles (327) + Card PNG lookup via index.txt
    vehicles = []
    matched_vcards = 0
    for v in veh_cat:
        vid = v["id"]
        j32 = tool.joaat32_str(vid)
        k64_hex = v["key"].lower().replace("0x", "").zfill(16)
        lbl_u32 = int(v["label"], 16) if v.get("label") else 0
        en_name = v["name"]
        card_png = ""
        for ck in canonical_card_keys([en_name, vid, f"{en_name} {vid}"]):
            if ck in veh_card_idx:
                card_png = veh_card_idx[ck]
                break
        if card_png:
            matched_vcards += 1
        zh_name = zh_strings.get(en_name, en_name)
        vehicles.append({
            "id": vid,
            "name": zh_name,
            "en": en_name,
            "joaat": j32,
            "key64": f"0x{k64_hex}",
            "label": lbl_u32,
            "card": card_png,
        })

    # 1.5 Extract Weapon Default Attachment Trees (_0x6B6CD5A2) from story000.rpf ZMT XMLs
    parse_zmt_h = lambda s: (int(s.strip(), 16) & 0xFFFFFFFF) if s and s.strip().lower().startswith("0x") else (tool.joaat32_str(s.strip()) if s and s.strip() else 0)
    weapon_trees_map = {}
    if WEAPON_TREES_JSON.is_file() and not SCRATCH_ZMT_9DB.is_file():
        weapon_trees_map = json.loads(WEAPON_TREES_JSON.read_text(encoding="utf-8"))
    elif SCRATCH_ZMT_9DB.is_file():
        preset_defs = {}
        weap_preset_ref = {}
        for zp in (SCRATCH_ZMT_A2C, SCRATCH_ZMT_9DB):
            if not zp.is_file():
                continue
            rt = ET.parse(zp).getroot()
            for it in rt.iter("Item"):
                sub = it.find("_0x063FA3F2")
                if sub is None:
                    continue
                st = sub.attrib.get("type", "")
                if st == "_0x6B6CD5A2":
                    kh = parse_zmt_h(sub.findtext("kEY", ""))
                    def _walk_comp(node):
                        arr = []
                        cel = node.find("_0xC53812FF")
                        if cel is not None:
                            for ci in cel.findall("Item"):
                                arr.append({
                                    "item": parse_zmt_h(ci.findtext("kEY", "")),
                                    "slot": parse_zmt_h(ci.findtext("_0xAC2F285C", "")),
                                    "eq": (ci.findtext("_0xEACC67FD", "true") or "true").lower() == "true",
                                    "qty": int(ci.findtext("_0x9EA8B8F4", "1") or "1"),
                                    "kids": _walk_comp(ci),
                                })
                        return arr
                    if kh:
                        preset_defs[kh] = _walk_comp(sub)
                elif st == "_0x78A842AD":
                    kh = parse_zmt_h(sub.findtext("kEY", ""))
                    pref = parse_zmt_h(sub.findtext("_0x093520C7", ""))
                    if kh and pref:
                        weap_preset_ref[kh] = pref
        for wh_u, pref_u in weap_preset_ref.items():
            if pref_u in preset_defs and preset_defs[pref_u]:
                weapon_trees_map[str(wh_u)] = preset_defs[pref_u]
        WEAPON_TREES_JSON.write_text(json.dumps(weapon_trees_map, separators=(",", ":")), encoding="utf-8")
        print(f"Built {WEAPON_TREES_JSON} ({WEAPON_TREES_JSON.stat().st_size:,} B, trees={len(weapon_trees_map)})")

    NON_PLAYABLE_WEAP_RE = re.compile(r"\b(bite|animal attack|cougar|alligator|shark|snake|boar|bear|panther|dog attack|deer|bird|vehicle weapon|drowning|bleeding|explosion|rammed|run over|fall)\b", re.IGNORECASE)

    # 2. Weapons (151 hashes + 207 weapon-details cards + index.txt verified existence + playable & attachment tree flags)
    wdetail_by_name = {}
    for w in wdetails_raw:
        wdetail_by_name[w["name"].lower()] = w
        if w.get("baseWeapon"):
            wdetail_by_name[w["baseWeapon"].lower()] = w

    weapons = []
    seen_wh = set()
    matched_wcards = 0
    for hk, wname in nj.get("weapons", {}).items():
        hu = int(hk, 16) & 0xFFFFFFFF
        seen_wh.add(hu)
        det = wdetail_by_name.get(wname.lower(), {})
        wcls_en = det.get("class", "Handguns" if "pistol" in wname.lower() else "Special")
        wcls_zh = WEAPON_CLASS_ZH.get(wcls_en, zh_strings.get(wcls_en, wcls_en))
        zh_wname = ITEM_NAME_ZH.get(wname, zh_strings.get(wname, wname))
        card_img = det.get("image", "")
        if card_img and not (weap_cards_dir / card_img).is_file():
            card_img = ""
        if not card_img:
            for ck in canonical_card_keys([wname, det.get("baseWeapon", ""), det.get("name", "")]):
                if ck in weap_card_idx:
                    card_img = weap_card_idx[ck]
                    break
        if card_img:
            matched_wcards += 1
        is_playable = not bool(NON_PLAYABLE_WEAP_RE.search(wname))
        has_tree = str(hu) in weapon_trees_map
        weapons.append({
            "hash": hu,
            "hex": f"0x{hu:08x}",
            "name": zh_wname,
            "en": wname,
            "category": wcls_zh,
            "maker": det.get("maker", ""),
            "damage": det.get("damage", ""),
            "magazine": det.get("magazine", ""),
            "realLife": det.get("realLife", ""),
            "card": card_img,
            "playable": is_playable,
            "hasAttachmentTree": has_tree,
        })
    print(f"Verified PNG cards matched: vehicles={matched_vcards}/{len(vehicles)}, weapons={matched_wcards}/{len(weapons)}")
    # Ensure Unarmed & Flashlight & common save hashes are present
    extra_weapons = [
        (1435859023, "徒手 (Unarmed)", "Unarmed", "近战与冷兵器", False),
        (2703273851, "随身战术手电/工具 (0xa120af7b)", "Tactical Tool", "特殊装备与工具", False),
    ]
    for hu, zn, en, cat, pl in extra_weapons:
        if hu not in seen_wh:
            weapons.append({"hash": hu, "hex": f"0x{hu:08x}", "name": zn, "en": en, "category": cat, "maker": "", "damage": "", "magazine": "", "realLife": "", "card": "", "playable": pl, "hasAttachmentTree": str(hu) in weapon_trees_map})
    weapons.sort(key=lambda x: (0 if x.get("playable", True) else 1, x["category"], x["en"]))

    # 3. Items & Ammo (241 items from names.json + official Rockstar 9db3b26141d4e80c.zmt stack caps)
    official_caps = json.loads(OFFICIAL_CAPS_JSON.read_text(encoding="utf-8")) if OFFICIAL_CAPS_JSON.is_file() else {}
    raw_item_slot_caps = official_caps.get("itemSlotCaps", {})
    raw_cash_slot_caps = {str(int(k, 16) & 0xFFFFFFFF): int(v) for k, v in official_caps.get("currencyCashSlotCaps", {}).items()}

    items = []
    seen_ih = set()
    for it in nj.get("items", []):
        hu = int(it["hash"], 16) & 0xFFFFFFFF
        if hu in seen_ih:
            continue
        seen_ih.add(hu)
        cat_en = it.get("category", "Misc")
        cat_zh = ITEM_CAT_ZH.get(cat_en, zh_strings.get(cat_en, cat_en))
        en_name = it.get("name", f"Item 0x{hu:08x}")
        zh_name = tr(en_name)
        desc_en = it.get("desc", "")
        desc_zh = zh_strings.get(desc_en, desc_en)
        sc_hex = raw_item_slot_caps.get(f"0x{hu:08x}", {})
        sc_u32 = {str(int(sk, 16) & 0xFFFFFFFF): int(sv) for sk, sv in sc_hex.items()}
        pos_caps = [v for v in sc_u32.values() if v > 0]
        if pos_caps:
            # Prefer standard player carry slots (ammo bag 0xb0117842, pocket 0xdfb35a06, toolbelt 0xc4de1c03, stash 0xe2f17c38)
            carry_pref = [sc_u32[str(sl)] for sl in (0xB0117842, 0xDFB35A06, 0xC4DE1C03, 0x086F81E5, 0xE2F17C38, 0xD7E2D44A, 0xB0B67F6B) if str(sl) in sc_u32 and sc_u32[str(sl)] > 0]
            max_cap = carry_pref[0] if carry_pref else max(pos_caps)
        elif any(v == -1 for v in sc_u32.values()):
            # Pantry / fridge consumables with -1 per-item cap use container stack (default 2 in fridge 0xd140c7b7, up to 10 in general)
            max_cap = 2 if str(0xD140C7B7) in sc_u32 and cat_zh in ("食品与零食", "饮品与能量", "酒类饮品") else 10
        else:
            max_cap = int(it.get("default_qty", 10) or 10)

        items.append({
            "hash": hu,
            "hex": f"0x{hu:08x}",
            "name": zh_name,
            "en": en_name,
            "category": cat_zh,
            "desc": desc_zh,
            "default_qty": it.get("default_qty", 10),
            "max_cap": max_cap,
            "slot_caps": sc_u32,
        })

    # 4. Wardrobe Items (10,264 items -> compact lookup + categorized catalog)
    wardrobe = []
    seen_ward = set()
    for wi in nj.get("wardrobe_items", []):
        ih_str = wi.get("item_hash") or wi.get("cat_hash")
        if not ih_str:
            continue
        hu = int(ih_str, 16) & 0xFFFFFFFF
        if hu in seen_ward:
            continue
        seen_ward.add(hu)
        slot_en = wi.get("slot", "tops")
        slot_zh = SLOT_ZH.get(slot_en, slot_en)
        en_name = wi.get("name", f"Clothing 0x{hu:08x}")
        wardrobe.append({
            "hash": hu,
            "cat_hash": int(wi["cat_hash"], 16) & 0xFFFFFFFF if wi.get("cat_hash") else 0,
            "slot": slot_en,
            "slot_zh": slot_zh,
            "name": zh_strings.get(en_name, en_name),
            "en": en_name,
            "gender": wi.get("gender", "U"),
        })

    # 5. Outfits (353)
    outfits = {}
    for hk, ov in nj.get("outfits", {}).items():
        hu = int(hk, 16) & 0xFFFFFFFF
        en_name = ov.get("name", str(ov)) if isinstance(ov, dict) else str(ov)
        outfits[str(hu)] = {
            "name": zh_strings.get(en_name, en_name),
            "en": en_name,
            "gender": ov.get("gender", "U") if isinstance(ov, dict) else "U",
        }

    # 6. Teleport Locations (152)
    locations = []
    for idx, loc in enumerate(nj.get("locations", [])):
        cat_en = loc.get("category", "Landmarks")
        cat_zh = LOC_CAT_ZH.get(cat_en, zh_strings.get(cat_en, cat_en))
        en_name = loc.get("name", f"Location #{idx+1}")
        zh_name = zh_strings.get(en_name, en_name)
        desc_en = loc.get("desc", "")
        locations.append({
            "id": idx,
            "category": cat_zh,
            "name": zh_name,
            "en": en_name,
            "x": round(float(loc["x"]), 4),
            "y": round(float(loc["y"]), 4),
            "z": round(float(loc["z"]), 4),
            "desc": zh_strings.get(desc_en, desc_en),
        })

    # 7. Radio Stations (24 from data.rpf/17c04d5d27d5ae28.zmt.xml)
    radios = [{"s32": 0, "hex": "0x00000000", "name": "关闭车载电台 (Radio Off)"}]
    KNOWN_RADIOS = {
        0xA7E557A1: "Flash FM · 罪恶城流行经典",
        0xE3D4F136: "Emotion 98.3 · 海岸抒情摇滚",
        0xBD3EE99F: "V-Rock · 雷奥奈达重金属摇滚",
        0xF3992334: "Fever 105 · 迈阿密灵魂迪斯科",
        0xF2082835: "Wave 103 · 新浪潮合成器流行",
        0x5869FB39: "Wildstyle · 街头嘻哈电台",
        0xA9A65866: "Espantoso · 拉丁爵士与萨尔萨",
        0xCBC02B72: "Vice City Public Radio (VCPR) · 脱口秀",
        0x6C585BEC: "K-Chat · 名人访谈电台",
        0x89290E4E: " Fresh 105 FM · 东岸说唱",
        0xBD4F1E73: "Paradise FM · 热带电子浩室",
        0xEF31C3E4: "Leonida Country · 南方乡村音乐",
    }
    if SCRATCH_META.exists():
        tree = ET.parse(SCRATCH_META)
        for idx, item in enumerate(tree.findall(".//Item")):
            el = item.find("_0x20B11317")
            if el is not None and el.text:
                hu = int(el.text.strip(), 16) & 0xFFFFFFFF
                s32 = struct.unpack("<i", struct.pack("<I", hu))[0]
                rname = KNOWN_RADIOS.get(hu, f"雷奥奈达广播电台 #{idx+1:02d} (0x{hu:08X})")
                radios.append({"s32": s32, "u32": hu, "hex": f"0x{hu:08x}", "name": rname})

    # 8. Stats dictionary (379 named stats + shop/weapon/vehicle cross-lookup for Code[36] target hashes)
    stats_dict = {}
    for hk, sv in nj.get("stats", {}).items():
        hu = int(hk, 16) & 0xFFFFFFFF
        en_name = sv.get("name", str(sv)) if isinstance(sv, dict) else str(sv)
        cat_en = sv.get("category", "other") if isinstance(sv, dict) else "other"
        cat_zh = STAT_CAT_ZH.get(cat_en, cat_en)
        stats_dict[str(hu)] = {
            "name": zh_strings.get(en_name, en_name),
            "en": en_name,
            "category": cat_zh,
        }

    # Universal 32-bit label resolver table for any hash (shopitem, tattoo, mod part, etc.)
    extra_labels = {}
    for s in shop_cat:
        if s.get("name"):
            for fld in ("key", "label"):
                if s.get(fld):
                    hu = int(s[fld], 16) & 0xFFFFFFFF
                    extra_labels[str(hu)] = zh_strings.get(s["name"], s["name"])

    # 9. Tattoos (1,458 official entries)
    tattoos_list = []
    for t in nj.get("tattoos", []):
        ih = int(t["item_hash"], 16) & 0xFFFFFFFF if t.get("item_hash") else 0
        ch = int(t["cat_hash"], 16) & 0xFFFFFFFF if t.get("cat_hash") else 0
        en_nm = t.get("name", f"Tattoo 0x{ih:08x}")
        zh_nm = zh_strings.get(en_nm, en_nm)
        zone_en = t.get("zone", "Other")
        zone_zh = TATTOO_ZONE_ZH.get(zone_en, zh_strings.get(zone_en, zone_en))
        if ih:
            extra_labels[str(ih)] = zh_nm
        if ch:
            extra_labels[str(ch)] = zh_nm
        tattoos_list.append({
            "hash": ih,
            "catHash": ch,
            "hex": f"0x{ih:08x}",
            "name": zh_nm,
            "en": en_nm,
            "zone": zone_zh,
            "slot": t.get("slot", ""),
            "gender": t.get("gender", "U"),
        })

    # 10. Vehicle Mod Items (27,400 official entries -> gta6_veh_mods.json + universal presets for UI)
    def classify_vmod(nm: str) -> str:
        low = nm.lower()
        if low.startswith("rim ") or "wheel rim" in low:
            return "轮毂"
        if low.startswith("tire "):
            return "轮胎"
        if "brake " in low:
            return "制动系统"
        if "respray" in low or "paint " in low:
            return "车漆与内饰配色"
        if "plate" in low:
            return "牌照与车牌框"
        if "engine" in low or "turbo" in low or "exhaust" in low or "suspension" in low or "transmission" in low:
            return "动力与底盘"
        return "外观与车身套件"

    veh_mods_full = {}
    universal_veh_mods = []
    for hk, mname in nj.get("vehicle_mod_items", {}).items():
        hu = int(hk, 16) & 0xFFFFFFFF
        mcat = classify_vmod(mname)
        zh_m = zh_strings.get(mname, mname)
        veh_mods_full[str(hu)] = {"name": zh_m, "en": mname, "cat": mcat}
        # Curate universal rims, tires, brakes, paint colors & plate frames for instant UI picker
        if any(mname.startswith(p) for p in ("Rim Universal", "Rim Muscle", "Rim Sport", "Tire ", "Brake Caliper", "Brake Disc", "Plate Frame", "Front Rear License Plate", "Respray Exterior", "Trim Paint Color")):
            if len(universal_veh_mods) < 900:
                universal_veh_mods.append({"hash": hu, "hex": f"0x{hu:08x}", "name": zh_m, "en": mname, "category": mcat})
    VEH_MODS_JSON.write_text(json.dumps(veh_mods_full, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"Built {VEH_MODS_JSON} ({VEH_MODS_JSON.stat().st_size:,} B, items={len(veh_mods_full)}, universal={len(universal_veh_mods)})")

    # 11. Official Story & Side Missions (145 entries enriched with common.rpf/70f56a0cbac35f94.xml <CMissions>)
    cm_meta = {}
    if SCRATCH_CMISSIONS.is_file():
        cm_root = ET.parse(SCRATCH_CMISSIONS).getroot()
        for it in cm_root.findall(".//Item"):
            mid = (it.findtext("MissionId") or "").strip()
            uidx_el = it.find("UniqueMissionIndex")
            uidx = int(uidx_el.attrib.get("value", "0")) if uidx_el is not None else 0
            tex = (it.findtext("TextureName") or "").strip()
            cm_meta[mid] = {"idx": uidx, "tex": tex}

    CHAPTER_ZH = {
        "Chapter 1": "第一章 · 礁岛与假释",
        "Chapter 2": "第二章 · 罪恶城风云",
        "Chapter 3": "第三章 · 盖尔霍恩港",
        "Chapter 4": "第四章 · 草河沼泽与安布罗西亚",
        "Chapter 5": "第五章 · 卡拉加山脉",
        "Chapter 6": "第六章 · 终局风暴",
        "Other / Story": "序章与自由支线",
    }
    missions_out = []
    for m in nj.get("missions", []):
        mid = m.get("mission_id", "")
        sh = int(m.get("script_hash", "0x0"), 16) & 0xFFFFFFFF
        id_hash = tool.joaat32_str(mid) if mid else 0
        cinfo = cm_meta.get(mid, {})
        tex = cinfo.get("tex", "")
        protag = "露西亚" if "_L_" in tex else ("杰森" if "_J_" in tex else ("双主角" if "_B_" in tex else "剧情"))
        ch_en = m.get("chapter", "Other / Story")
        ch_zh = CHAPTER_ZH.get(ch_en, zh_strings.get(ch_en, ch_en))
        en_nm = m.get("name", mid)
        zh_nm = zh_strings.get(en_nm, en_nm)
        desc_en = m.get("description", "")
        missions_out.append({
            "missionId": mid,
            "idHash": id_hash,
            "scriptHash": sh,
            "order": cinfo.get("idx", 999),
            "chapter": ch_zh,
            "protagonist": protag,
            "name": zh_nm,
            "en": en_nm,
            "desc": zh_strings.get(desc_en, desc_en),
        })
    missions_out.sort(key=lambda x: (x["order"], x["chapter"], x["en"]))

    folders_dict = {str(k & 0xFFFFFFFF): v for k, v in CONTAINER_FOLDER_ZH.items()}
    att_slots_dict = {str(k & 0xFFFFFFFF): v for k, v in ATTACHMENT_SLOT_ZH.items()}

    out_payload = {
        "version": "2.0.0",
        "vehicles": vehicles,
        "veh_mod_presets": universal_veh_mods,
        "weapons": weapons,
        "attachment_slots": att_slots_dict,
        "items": items,
        "wardrobe": wardrobe,
        "tattoos": tattoos_list,
        "outfits": outfits,
        "locations": locations,
        "radios": radios,
        "seasons": SEASON_PRESETS,
        "weathers": WEATHER_PRESETS,
        "vitals_schema": VITALS_SCHEMA,
        "rpg_attributes": RPG_ATTRIBUTES_META,
        "missions": missions_out,
        "stats": stats_dict,
        "folders": folders_dict,
        "cash_slot_caps": raw_cash_slot_caps,
        "financial_schema": FINANCIAL_SCHEMA,
        "extra_labels": extra_labels,
        "blocks": BLOCK_DESCRIPTIONS,
    }
    dict_path = DATA_DIR / "gta6_dict.json"
    dict_path.write_text(json.dumps(out_payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(
        f"Built {dict_path} ({dict_path.stat().st_size:,} B): "
        f"vehicles={len(vehicles)}, weapons={len(weapons)}, items={len(items)}, "
        f"wardrobe={len(wardrobe)}, tattoos={len(tattoos_list)}, missions={len(missions_out)}, "
        f"locations={len(locations)}, radios={len(radios)}, stats={len(stats_dict)}"
    )


# ===========================================================================
# 2. 原生高清绘制《罪城档案 · ViceArchive》品牌图标 (Vice.ico / mark.png) 与日落横幅 (vice_hero.png)
# ===========================================================================
def lerp_color(c1, c2, t):
    t = max(0.0, min(1.0, t))
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(len(c1)))


def build_brand_icon():
    sz = 512
    img = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    px = img.load()
    # Rounded squircle mask + Miami Vice sunset gradient (deep indigo -> magenta-coral -> warm gold)
    c_top = (18, 25, 58)
    c_mid = (196, 48, 122)
    c_bot = (252, 152, 74)
    rad = 116
    margin = 24
    for y in range(margin, sz - margin):
        ty = (y - margin) / (sz - 2 * margin)
        col = lerp_color(c_top, c_mid, ty / 0.56) if ty < 0.56 else lerp_color(c_mid, c_bot, (ty - 0.56) / 0.44)
        for x in range(margin, sz - margin):
            # Rounded rect SDF
            dx = max(margin + rad - x, 0, x - (sz - margin - rad))
            dy = max(margin + rad - y, 0, y - (sz - margin - rad))
            dist = math.hypot(dx, dy) - rad
            if dist <= 1.2:
                alpha = 255 if dist <= -0.8 else int(255 * (1.2 - dist) / 2.0)
                px[x, y] = (*col, alpha)

    draw = ImageDraw.Draw(img)
    # Glowing sun disc with synthwave horizontal blinds
    sun_cx, sun_cy, sun_r = 256, 232, 118
    sun_layer = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    spx = sun_layer.load()
    for y in range(sun_cy - sun_r, sun_cy + sun_r + 1):
        # Horizontal retro stripes in lower half of sun
        rel_y = (y - (sun_cy - sun_r)) / (2 * sun_r)
        if rel_y > 0.52 and int(rel_y * 26) % 3 == 0:
            continue
        sc = lerp_color((255, 245, 190), (255, 108, 135), rel_y)
        for x in range(sun_cx - sun_r, sun_cx + sun_r + 1):
            d = math.hypot(x - sun_cx, y - sun_cy) - sun_r
            if d <= 1.0:
                a = 240 if d <= -0.8 else int(240 * (1.0 - d) / 1.8)
                spx[x, y] = (*sc, a)
    img = Image.alpha_composite(img, sun_layer)
    draw = ImageDraw.Draw(img)

    # Crisp geometric 'VI' emblem in white/cyan glow
    # 'V' polygon
    v_poly = [(126, 152), (174, 152), (218, 306), (262, 152), (308, 152), (242, 366), (194, 366)]
    # 'I' polygon
    i_poly = [(330, 152), (380, 152), (380, 366), (330, 366)]
    shadow = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
    sdraw = ImageDraw.Draw(shadow)
    sdraw.polygon([(x, y + 10) for x, y in v_poly], fill=(14, 16, 40, 145))
    sdraw.polygon([(x, y + 10) for x, y in i_poly], fill=(14, 16, 40, 145))
    shadow = shadow.filter(ImageFilter.GaussianBlur(10))
    img = Image.alpha_composite(img, shadow)

    draw = ImageDraw.Draw(img)
    draw.polygon(v_poly, fill=(255, 255, 255, 250))
    draw.polygon(i_poly, fill=(110, 242, 255, 250))

    # Subtle inner border highlight
    draw.rounded_rectangle([margin, margin, sz - margin, sz - margin], radius=rad, outline=(255, 255, 255, 72), width=4)

    mark_128 = img.resize((128, 128), Image.Resampling.LANCZOS)
    mark_128.save(SRC_DIR / "mark.png", format="PNG")

    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    img.save(ROOT / "Vice.ico", format="ICO", sizes=ico_sizes)
    print(f"Built {ROOT / 'Vice.ico'} and {SRC_DIR / 'mark.png'}")


def build_hero_banner():
    w, h = 1600, 480
    img = Image.new("RGBA", (w, h), (13, 21, 38, 255))
    px = img.load()
    # Left dark navy (readable white text) -> Right Leonida Miami dusk glow (purple -> coral -> cyan water reflection)
    c_left = (11, 22, 40)
    c_sky_top = (25, 32, 74)
    c_sky_mid = (158, 52, 122)
    c_sky_low = (242, 134, 82)
    c_sea = (16, 36, 62)

    horizon = int(h * 0.72)
    for y in range(h):
        if y < horizon:
            ty = y / horizon
            sky = lerp_color(c_sky_top, c_sky_mid, ty / 0.58) if ty < 0.58 else lerp_color(c_sky_mid, c_sky_low, (ty - 0.58) / 0.42)
        else:
            ty = (y - horizon) / (h - horizon)
            sky = lerp_color((42, 74, 112), c_sea, ty)
        for x in range(w):
            tx = max(0.0, min(1.0, (x - w * 0.18) / (w * 0.68)))
            col = lerp_color(c_left, sky, tx * tx * (3 - 2 * tx))
            px[x, y] = (*col, 255)

    # Glowing sunset orb on the right side
    orb = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(orb)
    ocx, ocy, orad = int(w * 0.77), int(horizon - 22), 148
    for r in range(orad + 80, 0, -4):
        if r > orad:
            a = int(55 * (1 - (r - orad) / 80) ** 2)
            odraw.ellipse([ocx - r, ocy - r, ocx + r, ocy + r], fill=(255, 130, 120, a))
        else:
            t = r / orad
            col = lerp_color((255, 244, 196), (255, 112, 128), 1 - t * 0.7)
            odraw.ellipse([ocx - r, ocy - r, ocx + r, ocy + r], fill=(*col, 225))
    # Mask orb below horizon and add retro water shimmer stripes
    odraw.rectangle([0, horizon, w, h], fill=(0, 0, 0, 0))
    for i in range(14):
        ry = horizon + 8 + i * 9
        rw = int(orad * (0.95 - i * 0.055))
        if rw > 10:
            odraw.rounded_rectangle([ocx - rw, ry, ocx + rw, ry + 3], radius=2, fill=(255, 172, 130, max(18, 125 - i * 8)))
    img = Image.alpha_composite(img, orb)

    # Vice City skyline silhouette along the right horizon
    draw = ImageDraw.Draw(img)
    buildings = [
        (760, 48, 46), (812, 74, 38), (856, 112, 52), (916, 86, 40), (962, 148, 56),
        (1024, 95, 44), (1076, 172, 62), (1144, 124, 48), (1202, 82, 52), (1262, 138, 54),
        (1324, 188, 66), (1396, 108, 48), (1450, 146, 58), (1514, 92, 86),
    ]
    sky_col = (15, 23, 44, 242)
    for bx, bh, bw in buildings:
        by = horizon - bh
        draw.rectangle([bx, by, bx + bw, horizon], fill=sky_col)
        # Neon cyan/pink rooftop accent line
        neon = (88, 232, 255, 175) if (bx // 20) % 2 == 0 else (255, 96, 176, 170)
        draw.line([(bx + 4, by + 3), (bx + bw - 4, by + 3)], fill=neon, width=2)
        # Tiny lit windows
        for wy in range(by + 12, horizon - 8, 12):
            for wx in range(bx + 7, bx + bw - 8, 11):
                if ((wx * 17 + wy * 31) % 7) < 3:
                    wcol = (255, 218, 152, 115) if (wx + wy) % 2 == 0 else (110, 226, 255, 100)
                    draw.rectangle([wx, wy, wx + 4, wy + 5], fill=wcol)

    # Palm tree silhouettes in the foreground right
    def draw_palm(tx, base_y, trunk_h, curve_dx, scale=1.0):
        pts_l, pts_r = [], []
        steps = 18
        top_x, top_y = tx + curve_dx, base_y - trunk_h
        for s in range(steps + 1):
            t = s / steps
            cx = tx + curve_dx * (t ** 1.45)
            cy = base_y - trunk_h * t
            half_w = (9.5 * (1 - 0.62 * t)) * scale
            pts_l.append((cx - half_w, cy))
            pts_r.append((cx + half_w, cy))
        draw.polygon(pts_l + pts_r[::-1], fill=(10, 17, 33, 252))
        # Fronds
        fronds = [(-112, -18), (-96, 22), (-68, 56), (-82, -52), (108, -16), (95, 28), (64, 58), (76, -48), (-18, -72)]
        for fdx, fdy in fronds:
            fdx, fdy = fdx * scale, fdy * scale
            fpts = []
            for s in range(13):
                t = s / 12
                fx = top_x + fdx * t
                fy = top_y + fdy * t + 34 * scale * (t * t) - 18 * scale * math.sin(t * math.pi)
                fpts.append((fx, fy))
            for s in range(12, -1, -1):
                t = s / 12
                fx = top_x + fdx * t
                fy = top_y + fdy * t + 34 * scale * (t * t) - 6 * scale * math.sin(t * math.pi)
                fpts.append((fx, fy))
            draw.polygon(fpts, fill=(10, 17, 33, 248))

    draw_palm(1445, h + 10, 345, -52, 1.08)
    draw_palm(1532, h + 10, 265, -26, 0.84)
    draw_palm(1095, h + 10, 235, 32, 0.72)

    img.convert("RGB").save(SRC_DIR / "vice_hero.png", format="PNG", optimize=True)
    print(f"Built {SRC_DIR / 'vice_hero.png'} ({w}x{h})")


if __name__ == "__main__":
    build_dictionary()
    build_brand_icon()
    build_hero_banner()
