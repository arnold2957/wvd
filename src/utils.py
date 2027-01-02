import tkinter as tk  # script.py 通过 from utils import * 使用 tk.*
import json
import os
import copy
import sys
import subprocess
import cv2
import time
import numpy as np
import glob
import gettext
import threading
from loguru import logger
from datetime import datetime

# 基础模块包括:
# LOGGER. 将输入写入到logger.txt文件中.
# CONFIG. 保存和写入设置.
# CHANGES LOG. 弹窗展示更新文档.
# TOOLTIP. 鼠标悬停时的提示.

############################################
# Windows 下隐藏子进程的控制台窗口, 避免打包为 --noconsole 后闪现 cmd 黑框.
CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

############################################
def HardExit(code=0):
    """立即结束进程.

    os._exit() 在加载了 .NET / WebView2 之后会等待 DLL 卸载, 产生约两秒的卡顿;
    Windows 下直接结束自身进程, 跳过这段等待.
    """
    if os.name == "nt":
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), code)
    os._exit(code)

############################################
def ClearMotw(paths):
    """清除 Windows 文件的 MOTW (Zone.Identifier 数据流), 返回清除数量.

    手动下载/解压的安装包可能带有 MOTW, 会让 Windows 阻止 pythonnet 加载 DLL.
    """
    if os.name != "nt":
        return 0

    cleared = 0
    for path in dict.fromkeys(paths):
        try:
            os.remove(path + ":Zone.Identifier")
            cleared += 1
        except FileNotFoundError:
            pass
        except OSError as exc:
            # 卷不支持备用数据流时视为本来就没有 MOTW
            if getattr(exc, "winerror", None) in (1, 50):
                continue
            logger.warning(f"清除 MOTW 失败: {path}: {exc}")
    return cleared

############################################
# 全局停止开关与可中断等待.
GlobalStopEvent = threading.Event()
# 勾选"本次执行完毕后停止"时置位; 当前这一轮完成后由脚本置位 GlobalStopEvent.
StopAfterRunEvent = threading.Event()

class StopRequested(BaseException):
    """用户要求停止任务时抛出.

    继承 BaseException, 避免被各处的 except Exception 当成普通错误吞掉.
    由 Farm() 最外层统一捕获并执行收尾.
    """

class TaskAborted(BaseException):
    """可预期的任务错误(例如画质设置导致选项无法识别).

    抛出位置已用 logger.error 向用户说明了原因, 这里只需要中止任务,
    不需要输出调用堆栈. 继承 BaseException, 避免被各处的 except Exception
    当成普通错误吞掉. 由 Farm() 最外层统一捕获并执行收尾.
    """

def Sleep(t=1):
    # 原实现: time.sleep(t)
    # 等价性: 停止信号未设置时, Event.wait(timeout=t) 会一直阻塞到超时并返回 False,
    #         与 time.sleep(t) 的等待效果相同.
    # 停止信号已设置(或等待期间被设置)时立即返回 True, 抛出 StopRequested.
    if GlobalStopEvent.wait(timeout=t):
        raise StopRequested()

############################################

LOGS_FOLDER_NAME = "logs"
os.makedirs(LOGS_FOLDER_NAME, exist_ok=True)

# 移除 loguru 默认 handler，配置自定义 sinks
logger.remove()

# 文件日志：自动轮转（每天），保留 3 天，多进程安全（enqueue=True）
logger.add(
    os.path.join(LOGS_FOLDER_NAME, "log_{time:YYMMDD-HHMMSS}.txt"),
    rotation="1 day",
    retention="3 days",
    enqueue=True,
    level="DEBUG",
    format="{time:YYYY-MM-DD HH:mm:ss} - {level} - [{module}:{function}:{line}] - {message}",
    encoding="utf-8",
)

# 控制台输出（INFO 级别），可通过函数动态添加/移除
_console_handler_id = None

def RegisterConsoleHandler():
    """添加控制台日志输出（避免重复添加）"""
    global _console_handler_id
    if _console_handler_id is not None:
        return
    _console_handler_id = logger.add(
        sys.stdout,
        level="INFO",
        format="{time:YYYY-MM-DD HH:mm:ss} - {level} - {message}",
        enqueue=True,
    )

# 重定向标准输出/错误到 loguru
class LoggerStream:
    """自定义流，将输出重定向到 loguru"""
    def __init__(self, level):
        self.level = level
        self.buffer = ''

    def write(self, message):
        self.buffer += message
        while '\n' in self.buffer:
            line, self.buffer = self.buffer.split('\n', 1)
            if line:
                logger.log(self.level, line)

    def flush(self):
        if self.buffer:
            logger.log(self.level, self.buffer)
            self.buffer = ''

# 默认将 stdout/stderr 重定向到 loguru（可根据需要调用）
sys.stdout = LoggerStream("DEBUG")
sys.stderr = LoggerStream("ERROR")

# 自定义过滤器示例：只显示 summary 为 True 的记录
def summary_filter(record):
    return record["extra"].get("summary", False)

############################################
def ResourcePath(relative_path):
    """ 获取资源的绝对路径，适用于开发环境和 PyInstaller 打包环境 """
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    return os.path.join(base_path, relative_path)

def LoadJson(path):
    try:
        if os.path.exists(path):
            with open(path, 'r', encoding='utf-8') as f:
                loaded_config = json.load(f)
                return loaded_config
        else:
            return {}   
    except json.JSONDecodeError:
        logger.error(f"错误: 无法解析 {path}。将使用默认配置。")
        return {}
    except Exception as e:
        logger.error(f"错误: 加载配置时发生错误: {e}。将使用默认配置。")
        return {}

def LoadImage(path):
    try:
        img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            raise ValueError(f"[OpenCV 错误] 图片加载失败，路径可能不存在或图片损坏: {path}")
    except Exception as e:
        logger.error(f"加载图片失败: {str(e)}")
        return None
    return img

def SaveImage(scn, name=None, prefix = None):
    if not name:
        name = datetime.now().strftime('%y%m%d-%H%M%S.%f')[:-7]
    if not name.endswith(".png"):
        name = f"{name}.png"
    if prefix:
        name = f"{prefix}_{name}"
    file_path = os.path.join(LOGS_FOLDER_NAME, name)
    logger.info(f"截图已保存在{file_path}中.")
    cv2.imwrite(file_path, scn)

def CleanupOldLogFiles(days=3):
    """删除 logs 文件夹中超过指定天数的日志文件（.txt 和 .png）"""
    import time
    import glob

    now = time.time()
    cutoff = now - days * 86400  # 3 天前的秒数

    # 需要清理的文件模式
    patterns = [
        os.path.join(LOGS_FOLDER_NAME, "*.png"),        # 截图
        os.path.join(LOGS_FOLDER_NAME, "log_*.txt")     # 日志文件
    ]

    for pattern in patterns:
        for filepath in glob.glob(pattern):
            try:
                mtime = os.path.getmtime(filepath)
                if mtime < cutoff:
                    os.remove(filepath)
                    logger.debug(f"已删除过期文件: {filepath}")
            except Exception as e:
                logger.error(f"删除过期文件失败 {filepath}: {e}")
def CleanupUpdateTempFiles():
    """删除程序目录的 _update_restart.bat 和 __update_temp__ 文件夹"""
    import sys
    import shutil

    # 获取程序所在目录（兼容 PyInstaller 打包后的 exe 和普通脚本运行）
    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(sys.executable)     # 打包成 exe 时
    else:
        base_dir = os.path.dirname(os.path.abspath(__file__))  # 源码运行时

    # 需要清理的目标
    bat_path  = os.path.join(base_dir, "_update_restart.bat")
    temp_dir  = os.path.join(base_dir, "__update_temp__")

    # 1. 删除 _update_restart.bat
    if os.path.isfile(bat_path):
        try:
            os.remove(bat_path)
            logger.debug(f"已删除更新脚本: {bat_path}")
        except Exception as e:
            logger.error(f"删除更新脚本失败 {bat_path}: {e}")

    # 2. 删除 __update_temp__ 文件夹（含其内容）
    if os.path.isdir(temp_dir):
        try:
            shutil.rmtree(temp_dir, ignore_errors=False)
            logger.debug(f"已删除更新临时目录: {temp_dir}")
        except Exception as e:
            logger.error(f"删除更新临时目录失败 {temp_dir}: {e}")

CleanupUpdateTempFiles()
CleanupOldLogFiles()
############################################
CONFIG_FILE = 'config.json'
def SaveConfigToFile(config_data):
    try:
        with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
            json.dump(config_data, f, ensure_ascii=False, indent=4)
        logger.info(_("配置已保存。"))
        return True
    except Exception as e:
        logger.error(f"保存配置时发生错误: {e}")
        return False

def LoadRawConfigFromFile(config_file_path = CONFIG_FILE):
    if config_file_path == None:
        config_file_path = CONFIG_FILE
    return LoadJson((config_file_path))

def SetVarsInGeneralConfig(values):
    data = LoadRawConfigFromFile()
    general = data.get('GENERAL')
    if not isinstance(general, dict):
        general = {}
        data['GENERAL'] = general
    general.update(values)
    SaveConfigToFile(data)

def GetOneVarInGeneralConfig(var, default_value):
    data = LoadRawConfigFromFile()
    if 'GENERAL' in data:
        if var in data['GENERAL']:
            return data['GENERAL'][var]
    return default_value

############################################
LANGUAGE_SCRIPT = GetOneVarInGeneralConfig('LANGUAGE_SCRIPT', 'zh_CN')
LANGUAGE_GAME = GetOneVarInGeneralConfig('LANGUAGE_GAME', 'en_US')

localedir = ResourcePath("locale")
trans = gettext.translation('messages', localedir, languages=[LANGUAGE_SCRIPT], fallback=True)
trans.install()
_ = trans.gettext

###########################################
QUEST_FILE_BASE = 'resources/quest/quest.json'
QUEST_FILE_MOD = 'mod/quest.json'
def _build_quest_data():
    try:
        base_data = LoadJson(ResourcePath(QUEST_FILE_BASE))
    except (FileNotFoundError, json.JSONDecodeError) as e:
        logger.error(f"无法读取通用任务列表: {e}")
        raise

    merged = copy.deepcopy(base_data)

    if os.path.exists(QUEST_FILE_MOD):
        try:
            mod_data = LoadJson(QUEST_FILE_MOD)
        except (FileNotFoundError, json.JSONDecodeError) as e:
            logger.warning(f"无法读取自定义任务列表: {e}, 跳过合并.")
            mod_data = {}

        for mod_key, mod_info in mod_data.items():
            if "_TYPE" not in mod_info or mod_info["_TYPE"] not in ("dungeon", "quest"):
                logger.error(f"自定义任务 '{mod_key}' 具有不合法的_TYPE值, 跳过.")
                continue

            has_local_name = "questName" in mod_info
            has_en_name = "questName_en_US" in mod_info
            if not has_local_name and not has_en_name:
                logger.error(f"自定义任务 '{mod_key}' 缺少任务名或者英文任务名, 跳过.")
                continue

            if has_local_name and not has_en_name:
                mod_info["questName_en_US"] = mod_info["questName"]
            elif has_en_name and not has_local_name:
                mod_info["questName"] = mod_info["questName_en_US"]

            mod_info["questCategory"] = "自定义"
            mod_info["questCategory_en_US"] = "Custom Requests"

            final_key = mod_key
            while final_key in merged:
                final_key += "_mod"
                mod_info["questName"] += "_自定义"
                mod_info["questName_en_US"] += "_mod"
            merged[final_key] = mod_info
            if final_key != mod_key:
                logger.info(f"自定义任务的内部代号 '{mod_key}' 和现有任务冲突, 修改为 '{final_key}'.")

    return merged

QUEST_DATA = _build_quest_data()

QUEST_CATEGORY_ORDER = {
    "最新任务": 0,
    "WHATS NEW": 0,
    "主线前三章" : 3,
    "Chapter 1,2 and 3":3,
    "主线第四章": 4,
    "Chapter 4": 4,
    "任务洞窟": 10,
    "Request Caves": 10,
    "FFXI联动": 11,
    "FFXI Cave": 11,
    "妖精" : 12,
    "Faerie" : 12,
    "矿石" : 20,
    "Ore": 20,
    "钓鱼": 21,
    "FISHING":21,
    "月常": 30,
    "Monthly Requests": 30,
    "其他": 999,
    "Other": 999
    }

def BuildQuestReflection():
    try:
        data = QUEST_DATA
        quest_reflect_map = {}
        seen_names = set()
        
        for quest_code, quest_info in data.items():
            quest_name = quest_info.get(f"questName_{LANGUAGE_SCRIPT}", quest_info["questName"])
            if quest_name in seen_names:
                raise ValueError(f"Duplicate questName found: '{quest_name}'")
            seen_names.add(quest_name)
            category = quest_info.get(f"questCategory_{LANGUAGE_SCRIPT}", quest_info["questCategory"])
            quest_reflect_map.setdefault(category, {})[quest_name] = quest_code

        sorted_categories = sorted(
            quest_reflect_map.keys(),
            key=lambda c: (QUEST_CATEGORY_ORDER.get(c, float('inf')), c)
        )
        quest_reflect_map = {cat: quest_reflect_map[cat] for cat in sorted_categories}
        
        return quest_reflect_map
    except KeyError as e:
        raise KeyError(f"不存在'questName'属性: {e}.")
    except json.JSONDecodeError as e:
        logger.info(f"Error at line {e.lineno}, column {e.colno}: {e.msg}")
        logger.info(f"Problematic text: {e.doc[e.pos-30:e.pos+30]}")
        exit()
    except FileNotFoundError as e:
        raise FileNotFoundError(f"{e}")

###########################################
IMAGE_FOLDER = fr'resources/images'

def GetModPath(relative_path):
    """获取 mod 文件夹下的绝对路径。mod 位于程序根目录（exe 旁边或项目根目录）"""
    if getattr(sys, "frozen", False):
        base_dir = os.path.dirname(sys.executable)          # 打包后 exe 所在目录
    else:
        base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))  # 源码运行时项目根目录
    return os.path.join(base_dir, "mod", relative_path)

def GetImageLanguageCandidates():
    candidates = []
    for lang in (LANGUAGE_GAME, 'common'): #, 'en_US'):
        if lang and lang not in candidates:
            candidates.append(lang)
    return candidates

# 模板图片内存缓存: {(LANGUAGE_GAME, shortPathOfTarget): ndarray}
# 首次加载后常驻内存, 后续直接取用, 避免重复读盘和解码.
TEMPLATE_IMAGE_CACHE = {}
# 已加载过的图片名集合, 用于记录哪些图片已经加载
LOADED_TEMPLATE_IMAGES = set()

def IsTemplateImageLoaded(shortPathOfTarget):
    return (LANGUAGE_GAME, shortPathOfTarget) in TEMPLATE_IMAGE_CACHE

def ClearTemplateImageCache():
    TEMPLATE_IMAGE_CACHE.clear()
    LOADED_TEMPLATE_IMAGES.clear()

def _CacheTemplateImage(shortPathOfTarget, img):
    TEMPLATE_IMAGE_CACHE[(LANGUAGE_GAME, shortPathOfTarget)] = img
    LOADED_TEMPLATE_IMAGES.add(shortPathOfTarget)
    return img

def LoadTemplateImage(shortPathOfTarget):
    cache_key = (LANGUAGE_GAME, shortPathOfTarget)
    cached = TEMPLATE_IMAGE_CACHE.get(cache_key)
    if cached is not None:
        logger.debug(f"使用缓存图片: {shortPathOfTarget}")
        return cached

    logger.debug(f"加载图片: {shortPathOfTarget}")
    image_filename = f"{shortPathOfTarget}.png"
    candidates = GetImageLanguageCandidates()

    for lang in candidates:
        resource_path = ResourcePath(os.path.join(IMAGE_FOLDER, lang, image_filename))
        if os.path.isfile(resource_path):
            if (lang != LANGUAGE_GAME) and (lang != 'common'):
                logger.warning(f"图片 {shortPathOfTarget} 在语言 '{lang}' 下找到，但在当前语言 '{LANGUAGE_GAME}' 下未找到。")
            img = LoadImage(resource_path)
            if img is not None:
                return _CacheTemplateImage(shortPathOfTarget, img)

    mod_candidates = [
        os.path.join("images", image_filename),  # mod/images/...
        image_filename,                          # mod/...
    ]
    for rel in mod_candidates:
        mod_path = GetModPath(rel)
        if os.path.isfile(mod_path):
            logger.debug(f"在 mod 中找到图片: {mod_path}")
            img = LoadImage(mod_path)
            if img is not None:
                return _CacheTemplateImage(shortPathOfTarget, img)

    raise FileNotFoundError(f"图片 {shortPathOfTarget} 不可用")

def reflectImage(folder, lang=LANGUAGE_GAME):
    pattern = os.path.join(IMAGE_FOLDER, lang, folder, '*.png')
    full_pattern = ResourcePath(pattern)
    png_files = glob.glob(full_pattern)
    img = sorted([os.path.splitext(os.path.basename(f))[0] for f in png_files])
    return img

# 只扫描当前语言目录: resources/images/{LANGUAGE}/dialogueChoices/*.png
DIALOG_OPTION_IMAGE_LIST = reflectImage('dialogueChoices')

# 只扫描 common 目录: resources/images/common/spellskill/char/*.png
CHAR_IMAGE_LIST = reflectImage(os.path.join('spellskill', 'char'), lang='common')
CHAR_LIST = sorted(list({
    img.split('_')[0]
    for img in CHAR_IMAGE_LIST
}))

CHAR_DISPLAY_TO_ID = {_(c): c for c in CHAR_LIST}

# EOF