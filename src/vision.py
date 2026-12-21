from utils import *

def CutRoI(screenshot, roi):
    """
    screenshot: 输入图像
    roi: 列表，第一个元素是 (x, y, w, h) 作为main_rect，后续元素是需要涂黑的矩形
    返回: 只包含 main_rect 区域的图像，其中与其他 RoI 重叠的部分已被涂黑
    """
    if roi is None or len(roi) == 0:
        return screenshot

    # 第一个是 main_rect，其余是需要涂黑的区域
    main_rect = roi[0]
    other_rects = roi[1:] if len(roi) > 1 else []

    img_h, img_w = screenshot.shape[:2]

    # 在原图上直接涂黑其他 RoI（注意边界裁剪）
    for rect in other_rects:
        x, y, w, h = rect
        x_start = max(0, x)
        y_start = max(0, y)
        x_end = min(img_w, x + w)
        y_end = min(img_h, y + h)

        if x_start < x_end and y_start < y_end:
            screenshot[y_start:y_end, x_start:x_end] = 0

    # 裁剪出 roi1 区域
    x1, y1, w1, h1 = main_rect
    x1_start = max(0, x1)
    y1_start = max(0, y1)
    x1_end = min(img_w, x1 + w1)
    y1_end = min(img_h, y1 + h1)

    if x1_start >= x1_end or y1_start >= y1_end:
        logger.error("错误:roi1范围无效.")
        return screenshot  # 无效 roi1，返回原图

    main_img = screenshot[y1_start:y1_end, x1_start:x1_end].copy()
    return main_img
def WrapImage(image,r,g,b):
    scn_b = image * np.array([b, g, r])
    return np.clip(scn_b, 0, 255).astype(np.uint8)
def MinusImage(image,r,g,b):
    scn_b = image - np.array([b, g, r])
    return np.clip(scn_b, 0, 255).astype(np.uint8)

########################################################################
def _check(screenImage, template, roi = None, outputMatchResult = False, shortPathOfTarget = None):
    screenshot = screenImage.copy()
    if (screenshot is None) or (screenshot.size == 0) or (bool(np.all(screenshot == screenshot[0, 0]))):
        logger.debug(_("截图数据无效"))
        return None, 0
    pos = None
    search_area = CutRoI(screenshot, roi)
    try:
        result = cv2.matchTemplate(search_area, template, cv2.TM_CCOEFF_NORMED)
    except Exception as e:
            logger.error("{a}".format(a=e))
            logger.info("{a}".format(a=e))
            if isinstance(e, (cv2.error)):
                logger.info(_("cv2异常."))
                # SaveImage(screenshot,"cv2异常")
                return None, 0

    underscore, max_val, underscore, max_loc = cv2.minMaxLoc(result)

    if outputMatchResult:
        SaveImage(search_area,prefix = f"check_origin_{shortPathOfTarget}")
        cv2.rectangle(search_area, max_loc, (max_loc[0] + template.shape[1], max_loc[1] + template.shape[0]), (0, 255, 0), 1)
        SaveImage(search_area,prefix = f"check_matched_{shortPathOfTarget}")

    if roi is None or len(roi) == 0:
        pos=[max_loc[0] + template.shape[1]//2,
                max_loc[1] + template.shape[0]//2]
    else:
        pos=[roi[0][0] + max_loc[0] + template.shape[1]//2,
                roi[0][1] + max_loc[1] + template.shape[0]//2]
    return pos,max_val
def CheckIf(screenImage, shortPathOfTarget, roi = None, outputMatchResult = False):
    pos, max_val = _check(screenImage, LoadTemplateImage(shortPathOfTarget), roi, outputMatchResult,shortPathOfTarget)

    if max_val < 0.8:
        logger.debug(_("匹配失败: {a}的匹配程度为{b:.2f}%, 不足阈值.".format(a=shortPathOfTarget, b=max_val*100)))
        return None
    else:
        logger.debug(_("匹配成功: {a}的匹配程度为{b:.2f}%, 位于{c}.".format(a=shortPathOfTarget, b=max_val*100,c=pos)))
        return pos
def CheckHow(screenImage, shortPathOfTarget, roi = None, outputMatchResult = False):
    pos, max_val = _check(screenImage, LoadTemplateImage(shortPathOfTarget), roi, outputMatchResult,shortPathOfTarget)

    logger.debug(_("匹配检测: {a}的匹配程度为{b:.2f}%, 位于{c}.".format(a=shortPathOfTarget,b=max_val*100, c=pos)))
    return max_val
def CheckIf_MultiRect(screenImage, shortPathOfTarget):
    template = LoadTemplateImage(shortPathOfTarget)
    screenshot = screenImage
    result = cv2.matchTemplate(screenshot, template, cv2.TM_CCOEFF_NORMED)

    threshold = 0.8
    ys, xs = np.where(result >= threshold)
    h, w = template.shape[:2]
    rectangles = list([])

    for (x, y) in zip(xs, ys):
        rectangles.append([x, y, w, h])
        rectangles.append([x, y, w, h]) # 复制两次, 这样groupRectangles可以保留那些单独的矩形.
    rectangles, underscore = cv2.groupRectangles(rectangles, groupThreshold=1, eps=0.5)
    pos_list = []
    for rect in rectangles:
        x, y, rw, rh = rect
        center_x = x + rw // 2
        center_y = y + rh // 2
        pos_list.append([center_x, center_y])
        # cv2.rectangle(screenshot, (x, y), (x + w, y + h), (0, 255, 0), 2)
    # cv2.imwrite("Matched_Result.png", screenshot)
    return pos_list
def CheckIf_FocusCursor(screenImage, shortPathOfTarget):
    template = LoadTemplateImage(shortPathOfTarget)
    screenshot = screenImage
    result = cv2.matchTemplate(screenshot, template, cv2.TM_CCOEFF_NORMED)

    threshold = 0.80
    underscore, max_val, underscore, max_loc = cv2.minMaxLoc(result)
    logger.debug(_("搜索到疑似{a}, 匹配程度:{b:.2f}%".format(a=shortPathOfTarget, b=max_val*100)))
    if max_val >= threshold:
        if max_val<=0.9:
            logger.debug(_("警告: {a}的匹配程度超过了80%但不足90%".format(a=shortPathOfTarget)))

        cropped = screenshot[max_loc[1]:max_loc[1]+template.shape[0], max_loc[0]:max_loc[0]+template.shape[1]]
        SIZE = 15 # size of cursor 光标就是这么大
        left = (template.shape[1] - SIZE) // 2
        right =  left+ SIZE
        top = (template.shape[0] - SIZE) // 2
        bottom =  top + SIZE
        midimg_scn = cropped[top:bottom, left:right]
        miding_ptn = template[top:bottom, left:right]
        # SaveImage(midimg_scn,"miding_scn.png", )
        # SaveImage(miding_ptn,"miding_ptn.png")
        gray1 = cv2.cvtColor(midimg_scn, cv2.COLOR_BGR2GRAY)
        gray2 = cv2.cvtColor(miding_ptn, cv2.COLOR_BGR2GRAY)
        mean_diff = cv2.absdiff(gray1, gray2).mean()/255
        logger.debug(_("中心匹配检查:{a:.2f}".format(a=mean_diff)))

        if mean_diff<0.2:
            return True
    return False
def CheckIf_ReachPosition(screenImage,targetInfo):
    screenshot = screenImage
    position = targetInfo.roi
    position = [max(33, min(position[0], 866)), max(33, min(position[1], 1566))]
    cropped = screenshot[position[1]-33:position[1]+33, position[0]-33:position[0]+33]

    for i in range(4):
        pos, max_val = _check(cropped, LoadTemplateImage(f"cursor_{i}"))

        logger.debug(_("目标格搜索{a}, 匹配程度:{b:.2f}%".format(a=position, b=max_val*100)))
        if max_val > 0.8:
            logger.debug(_("已达到检测阈值."))
            return None 
    return position

_STAIR_TEXT_NAME_LIST = []
def CheckIf_StairName(screenImage, stairName, save_on_failure=True):
    """判断当前地图画面是否处于 stairName 对应楼层.

    stairName:
      - None / "" / [] -> True（不限制楼层）
      - str            -> 单个楼层标识模板
      - list[str]      -> 任一模板命中即 True
    返回三态:
      - True  -> 确定处于目标楼层
      - False -> 确定不在目标楼层（请求模板均可用且均未命中）
      - None  -> 无法判定（截图无效、请求模板不可用等）
    600x50 的楼层名文字模板走固定 ROI(150,65,600,50) 的灰度+Otsu 二值化误差比对,
    且要求目标模板同时是所有楼层名模板中误差率最低的, 避免相似楼层名(如 R6/R9)误判;
    其它（如 stair_1/2/3 楼层标记图标）走整屏模板匹配.
    确定匹配失败时按 save_on_failure 保存截图.
    """
    STAIR_NAME_TEXT_SIZE = (50, 600)      # 楼层名文字模板尺寸 (h, w)
    STAIR_NAME_TEXT_ROI = [[150, 65, 600, 50]]
    STAIR_NAME_TEXT_NEW_WIDTH = 613
    STAIR_NAME_TEXT_CROP_LEFT = 6
    STAIR_NAME_TEXT_CROP_RIGHT = 7
    STAIR_NAME_MATCH_THRESHOLD = 0.80
    STAIR_NAME_TEXT_ERROR_THRESHOLD = 0.1

    if not stairName:
        return True
    if isinstance(stairName, str):
        stairNames = [stairName]
    else:
        stairNames = list(stairName)
    if not stairNames:
        return True

    if (screenImage is None) or (screenImage.size == 0) or (bool(np.all(screenImage == screenImage[0, 0]))):
        logger.error(_("截图数据无效, 无法判定楼层."))
        return None

    screenshot = screenImage.copy()

    # 按模板类型分类: 楼层名文字模板 vs 楼层标记图标等其它模板
    text_names = []
    icon_templates = []
    templateUnavailable = False
    for name in stairNames:
        try:
            template = LoadTemplateImage(name)
        except FileNotFoundError as e:
            logger.error(_("模板[{a}]加载失败: {b}, 跳过该模板.".format(a=name, b=e)))
            templateUnavailable = True
            continue
        if template is None:
            templateUnavailable = True
            continue
        # stair_可能会有两种图片, 一种是固定位置的文本
        if template.shape[:2] == STAIR_NAME_TEXT_SIZE:
            text_names.append(name)
        # 第二种是地图上的图标, 比如楼梯口.
        else:
            icon_templates.append((name, template))

    search_area = None
    # 固定位置的文本
    if text_names:
        search_area = CutRoI(screenshot, STAIR_NAME_TEXT_ROI)
        screen_gray = cv2.cvtColor(search_area, cv2.COLOR_BGR2GRAY) if search_area.ndim == 3 else search_area
        not_use, screen_bin = cv2.threshold(screen_gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

        # 所有可用楼层名文字模板只扫描一次, 用于相似模板间取最优匹配
        if not _STAIR_TEXT_NAME_LIST:
            roots = [ResourcePath(os.path.join(IMAGE_FOLDER, lang)) for lang in GetImageLanguageCandidates()]
            roots.append(GetModPath(os.path.join("images")))
            all_names = []
            seen = set()
            for root in roots:
                if not os.path.isdir(root):
                    continue
                for path in sorted(glob.glob(os.path.join(root, "**", "stair*.png"), recursive=True)):
                    name = os.path.relpath(path, root).replace(os.sep, "/")[:-4]
                    if name in seen:
                        continue
                    seen.add(name)
                    try:
                        template = LoadTemplateImage(name)
                    except FileNotFoundError:
                        continue
                    if template is not None and template.shape[:2] == STAIR_NAME_TEXT_SIZE:
                        all_names.append(name)
            _STAIR_TEXT_NAME_LIST.extend(all_names)

        candidate_names = list(_STAIR_TEXT_NAME_LIST)
        for name in text_names:
            if name not in candidate_names:
                candidate_names.append(name)

        accepted_rates = {}
        rival_min_rate = 1.0
        rival_min_name = None
        # 因为某个奇怪的bug文本会被缩放 所以要进行两种缩放尺度的对比
        for name in candidate_names:
            template = LoadTemplateImage(name)
            template_gray = cv2.cvtColor(template, cv2.COLOR_BGR2GRAY) if template.ndim == 3 else template
            not_use, template_bin = cv2.threshold(template_gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

            th = template.shape[0]
            scaled = cv2.resize(template, (STAIR_NAME_TEXT_NEW_WIDTH, th), interpolation=cv2.INTER_LINEAR)
            scaled = scaled[:, STAIR_NAME_TEXT_CROP_LEFT:STAIR_NAME_TEXT_NEW_WIDTH - STAIR_NAME_TEXT_CROP_RIGHT]
            scaled_gray = cv2.cvtColor(scaled, cv2.COLOR_BGR2GRAY) if scaled.ndim == 3 else scaled
            not_use, scaled_bin = cv2.threshold(scaled_gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)

            h = min(screen_bin.shape[0], template_bin.shape[0])
            w = min(screen_bin.shape[1], template_bin.shape[1])
            rate_before = int(np.count_nonzero(screen_bin[:h, :w] != template_bin[:h, :w])) / (h * w)

            h2 = min(screen_bin.shape[0], scaled_bin.shape[0])
            w2 = min(screen_bin.shape[1], scaled_bin.shape[1])
            rate_after = int(np.count_nonzero(screen_bin[:h2, :w2] != scaled_bin[:h2, :w2])) / (h2 * w2)

            if rate_after < rate_before:
                rate, stage = rate_after, "缩放后"
            else:
                rate, stage = rate_before, "缩放前"

            if name in text_names:
                accepted_rates[name] = (rate, stage)
            elif rate < rival_min_rate:
                rival_min_rate, rival_min_name = rate, name

        if accepted_rates:
            accepted_min_name = min(accepted_rates, key=lambda n: accepted_rates[n][0])
            accepted_min_rate, accepted_min_stage = accepted_rates[accepted_min_name]

            if accepted_min_rate <= STAIR_NAME_TEXT_ERROR_THRESHOLD:
                if rival_min_name is None or accepted_min_rate < rival_min_rate:
                    logger.debug(_("楼层名匹配成功: 模板[{n}], 阶段[{s}], 误差率{r:.2f}%.".format(
                        n=accepted_min_name, s=accepted_min_stage, r=accepted_min_rate * 100)))
                    return True

                logger.debug(_("楼层名匹配失败: 最佳目标[{n}]{r1:.2f}% 被同样或更相似的模板[{m}]{r2:.2f}% 否决.".format(
                    n=accepted_min_name, r1=accepted_min_rate * 100, m=rival_min_name, r2=rival_min_rate * 100)))
            else:
                logger.debug(_("楼层名匹配失败: 最佳模板[{n}], 阶段[{s}], 误差率{r:.2f}%, 超过阈值{c:.0f}%.".format(
                    n=accepted_min_name, s=accepted_min_stage, r=accepted_min_rate * 100, c=STAIR_NAME_TEXT_ERROR_THRESHOLD * 100)))

    # 地图上的图标
    for name, template in icon_templates:
        pos, max_val = _check(screenshot, template)
        logger.debug(_("楼层验证中, 目标楼层标识{a}, 匹配程度:{b:.2f}%".format(a=name, b=max_val * 100)))
        if max_val > STAIR_NAME_MATCH_THRESHOLD:
            logger.debug(_("楼层验证判定通过, 当前处于正确楼层."))
            return True

    if templateUnavailable or not (text_names or icon_templates):
        logger.error(_("楼层验证无法判定: 目标{a}存在不可用的模板.".format(a=stairNames)))
        return None

    logger.info(_("楼层验证失败: 目标{a}未匹配.".format(a=stairNames)))
    if save_on_failure:
        if search_area is not None:
            SaveImage(search_area, prefix="failed_floor_check")
        SaveImage(screenshot, prefix="failed_floor_check_full")
    return False
def CheckIf_fastForwardOff(screenImage):
    position = [240,1490]
    template =  LoadTemplateImage(f"fastforward_off")
    screenshot =  screenImage
    cropped = screenshot[position[1]-50:position[1]+50, position[0]-50:position[0]+50]
    
    result = cv2.matchTemplate(cropped, template, cv2.TM_CCOEFF_NORMED)
    underscore, max_val, underscore, max_loc = cv2.minMaxLoc(result)
    threshold = 0.80
    pos=[position[0]+max_loc[0] - cropped.shape[1]//2, position[1]+max_loc[1] -cropped.shape[0]//2]

    if max_val > threshold:
        logger.info(_("快进未开启, 即将开启.{a}".format(a=pos)))
        return pos
    return None

###########################################
SHAPE_TEMPLATE = {}
def registerTemplate(path, to_gray=True):
    img = LoadTemplateImage(path)

    if to_gray and img.ndim == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    if img.dtype == np.uint8:
        gray = img
    else:
        img = img.astype(np.float32)
        if img.max() <= 1.0:
            img = img * 255.0
        gray = np.clip(img, 0, 255).astype(np.uint8)
    tmpl_f = gray.astype(np.float32) / 255.0

    gx_t = cv2.Sobel(tmpl_f, cv2.CV_32F, 1, 0, ksize=3)
    gy_t = cv2.Sobel(tmpl_f, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.sqrt(gx_t ** 2 + gy_t ** 2) + 1e-6

    SHAPE_TEMPLATE[path] = {
        'gray':  gray,
        'gx_t':  gx_t / mag,
        'gy_t':  gy_t / mag,
        'side':  min(gray.shape[:2]),
        'shape': gray.shape[:2],
        'src':   img,
    }
    return SHAPE_TEMPLATE[path]
def loadShapeTemplate(name):
    if name in SHAPE_TEMPLATE:
        return SHAPE_TEMPLATE[name]
    else:
        return registerTemplate(name)
def checkShape(channel, tmpl_name,
               threshold=0.5, min_area=10.0, dedup_dist=None):
    t = loadShapeTemplate(tmpl_name)
    gx_t, gy_t = t['gx_t'], t['gy_t']

    if dedup_dist is None:
        dedup_dist = 0.5 * t['side']

    blurred = cv2.GaussianBlur(channel, (5, 5), 0)
    gx = cv2.Sobel(blurred, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(blurred, cv2.CV_32F, 0, 1, ksize=3)

    resp = (cv2.filter2D(gx, -1, gx_t, borderType=cv2.BORDER_CONSTANT) +
            cv2.filter2D(gy, -1, gy_t, borderType=cv2.BORDER_CONSTANT))

    max_val = resp.max()
    if max_val <= 0:
        return [], None

    norm_resp = resp / max_val
    binary = (norm_resp >= threshold).astype(np.uint8) * 255
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    detections = []
    for cnt in contours:
        if cv2.contourArea(cnt) < min_area:
            continue
        x, y, w, h = cv2.boundingRect(cnt)
        cx, cy = x + w // 2, y + h // 2
        score = float(norm_resp[y:y + h, x:x + w].max())
        detections.append({'center': (cx, cy), 'score': score, 'bbox': (x, y, w, h)})

    detections.sort(key=lambda d: d['score'], reverse=True)
    kept = []
    for det in detections:
        cx, cy = det['center']
        if not any((cx - k['center'][0]) ** 2 + (cy - k['center'][1]) ** 2 < dedup_dist ** 2
                   for k in kept):
            kept.append(det)

    return kept, norm_resp

def StateCombat_DetectArrow(screenshot):
    t = loadShapeTemplate("spellskill/arrow/mask3")
    dedup_dist = 0.5 * t['side']

    gray = cv2.cvtColor(screenshot, cv2.COLOR_BGR2GRAY)
    r_channel = screenshot[:, :, 2]
    channel_data = [('Grey', gray), ('R', r_channel)]

    all_detections = []
    for label, ch in channel_data:
        dets, _ = checkShape(ch, "spellskill/arrow/mask3",
                             threshold=0.5, min_area=10,
                             dedup_dist=dedup_dist)
        for d in dets:
            d['label'] = label
            all_detections.append(d)

    all_detections.sort(key=lambda d: d['score'], reverse=True)
    kept = []
    for det in all_detections:
        cx, cy = det['center']
        if not any((cx - k['center'][0]) ** 2 + (cy - k['center'][1]) ** 2 < dedup_dist ** 2
                   for k in kept):
            kept.append(det)

    marked_img = screenshot.copy()
    for det in kept:
        x, y, w, h = det['bbox']
        cv2.rectangle(marked_img, (x, y), (x + w, y + h), (0, 255, 0), 2)
        cv2.putText(marked_img, f'{det["label"]}:{det["score"]:.2f}', (x, y - 5),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)

    results = [(d['center'][0], d['center'][1], d['score'], d['label']) for d in kept]
    return results, marked_img
def Fishing_DetectBobber(screenshot):
    t = loadShapeTemplate("fishing/bobber")
    bobber = t['gray']
    side = t['side']

    r_channel = screenshot[:, :, 2].astype(np.float32)
    r_scaled = np.clip((r_channel - 14.0) * (255.0 / 86.0), 0, 255).astype(np.uint8)

    kept, _ = checkShape(r_scaled, "fishing/bobber",
                         threshold=0.5, min_area=10,
                         dedup_dist=0.5 * side)

    H, W = screenshot.shape[:2]
    final = []
    for det in kept:
        cx, cy = det['center']
        x1, y1 = max(cx - side // 2, 0), max(cy - side // 2, 0)
        x2 = min(cx + side // 2, W - 1)
        y2 = min(cy + side // 2, H - 1)
        roi = r_scaled[y1:y2, x1:x2]
        if roi.size == 0:
            continue
        tmpl = cv2.resize(bobber, (roi.shape[1], roi.shape[0]))
        match_score = float(
            (cv2.matchTemplate(roi, tmpl, cv2.TM_CCOEFF_NORMED)[0][0] + 1.0) / 2.0
        )
        det['match_score'] = match_score
        if det['score'] >= 0.9 and match_score >= 0.8:
            final.append(det)

    marked = r_scaled.copy()
    for det in final:
        cx, cy = det['center']
        x1, y1 = max(cx - side // 2, 0), max(cy - side // 2, 0)
        x2 = min(cx + side // 2, marked.shape[1] - 1)
        y2 = min(cy + side // 2, marked.shape[0] - 1)
        cv2.rectangle(marked, (x1, y1), (x2, y2), 255, 2)
        cv2.putText(marked, f'DF:{det["score"]:.2f}', (x1, y1 - 5),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, 255, 1)
        cv2.putText(marked, f'MA:{det["match_score"]:.2f}', (x1, y1 - 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, 255, 1)

    return [(d['center'][0], d['center'][1], d['score'], d['match_score'])
            for d in final], marked
