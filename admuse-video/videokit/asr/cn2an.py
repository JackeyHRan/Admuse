"""中文数词双向转换与 ASR 精确数值归一化，仅使用 Python 标准库。

来源：https://github.com/Ailln/cn2an
上游提交：7c9ba0770b129960d9b6e6c6b2b46c00ec580778
合并 cn2an.py、an2cn.py 和 conf.py；字符预处理仅覆盖数字相关繁体和全角字符。

MIT License

Copyright (c) 2017 Ailln

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation, localcontext
from fractions import Fraction
from typing import Union
from warnings import warn

# 数字相关繁体映射；不对普通中文文本做繁简转换。
_NUMERAL_TRANSLATION = str.maketrans({
    **{chr(code): chr(code - 0xFEE0) for code in range(0xFF01, 0xFF5F)},
    '貳': '贰', '參': '叁', '陸': '陆', '萬': '万', '億': '亿',
    '負': '负', '圓': '圆', '兩': '两', '仨': '三', '\u3000': ' ',
})


def _normalize_numerals(text: str) -> str:
    """只规范数词中的字符，不引入全量语言预处理依赖。"""
    return text.translate(_NUMERAL_TRANSLATION)


NUMBER_CN2AN = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "壹": 1,
    "幺": 1,
    "二": 2,
    "贰": 2,
    "两": 2,
    "三": 3,
    "叁": 3,
    "四": 4,
    "肆": 4,
    "五": 5,
    "伍": 5,
    "六": 6,
    "陆": 6,
    "七": 7,
    "柒": 7,
    "八": 8,
    "捌": 8,
    "九": 9,
    "玖": 9,
}
UNIT_CN2AN = {
    "十": 10,
    "拾": 10,
    "百": 100,
    "佰": 100,
    "千": 1000,
    "仟": 1000,
    "万": 10000,
    "亿": 100000000,
}
UNIT_LOW_AN2CN = {
    10: "十",
    100: "百",
    1000: "千",
    10000: "万",
    100000000: "亿",
}
NUMBER_LOW_AN2CN = {
    0: "零",
    1: "一",
    2: "二",
    3: "三",
    4: "四",
    5: "五",
    6: "六",
    7: "七",
    8: "八",
    9: "九",
}
NUMBER_UP_AN2CN = {
    0: "零",
    1: "壹",
    2: "贰",
    3: "叁",
    4: "肆",
    5: "伍",
    6: "陆",
    7: "柒",
    8: "捌",
    9: "玖",
}
UNIT_LOW_ORDER_AN2CN = [
    "",
    "十",
    "百",
    "千",
    "万",
    "十",
    "百",
    "千",
    "亿",
    "十",
    "百",
    "千",
    "万",
    "十",
    "百",
    "千",
]
UNIT_UP_ORDER_AN2CN = [
    "",
    "拾",
    "佰",
    "仟",
    "万",
    "拾",
    "佰",
    "仟",
    "亿",
    "拾",
    "佰",
    "仟",
    "万",
    "拾",
    "佰",
    "仟",
]
STRICT_CN_NUMBER = {
    "零": "零",
    "一": "一壹",
    "二": "二贰",
    "三": "三叁",
    "四": "四肆",
    "五": "五伍",
    "六": "六陆",
    "七": "七柒",
    "八": "八捌",
    "九": "九玖",
    "十": "十拾",
    "百": "百佰",
    "千": "千仟",
    "万": "万",
    "亿": "亿",
}
NORMAL_CN_NUMBER = {
    "零": "零〇",
    "一": "一壹幺",
    "二": "二贰两",
    "三": "三叁仨",
    "四": "四肆",
    "五": "五伍",
    "六": "六陆",
    "七": "七柒",
    "八": "八捌",
    "九": "九玖",
    "十": "十拾",
    "百": "百佰",
    "千": "千仟",
    "万": "万",
    "亿": "亿",
}


class An2Cn(object):
    def __init__(self) -> None:
        self.all_num = "0123456789"
        self.number_low = NUMBER_LOW_AN2CN
        self.number_up = NUMBER_UP_AN2CN
        self.mode_list = ["low", "up", "rmb", "direct"]

    def an2cn(self, inputs: Union[str, int, float] = None, mode: str = "low") -> str:
        """阿拉伯数字转中文数字

        :param inputs: 阿拉伯数字
        :param mode: low 小写数字，up 大写数字，rmb 人民币大写，direct 直接转化
        :return: 中文数字
        """
        if inputs is not None and inputs != "":
            if mode not in self.mode_list:
                raise ValueError(f"mode 仅支持 {str(self.mode_list)} ！")

            # 将数字转化为字符串，这里会有Python会自动做转化
            # 1. -> 1.0 1.00 -> 1.0 -0 -> 0
            if not isinstance(inputs, str):
                inputs = self.__number_to_string(inputs)

            # 数据预处理：
            # 1. 繁体转简体
            # 2. 全角转半角
            inputs = _normalize_numerals(inputs)

            # 检查数据是否有效
            self.__check_inputs_is_valid(inputs)

            # 判断正负
            if inputs[0] == "-":
                sign = "负"
                inputs = inputs[1:]
            else:
                sign = ""

            if mode == "direct":
                output = self.__direct_convert(inputs)
            else:
                # 切割整数部分和小数部分
                split_result = inputs.split(".")
                len_split_result = len(split_result)
                if len_split_result == 1:
                    # 不包含小数的输入
                    integer_data = split_result[0]
                    if mode == "rmb":
                        output = self.__integer_convert(integer_data, "up") + "元整"
                    else:
                        output = self.__integer_convert(integer_data, mode)
                elif len_split_result == 2:
                    # 包含小数的输入
                    integer_data, decimal_data = split_result
                    if mode == "rmb":
                        int_data = self.__integer_convert(integer_data, "up")
                        dec_data = self.__decimal_convert(decimal_data, "up")
                        len_dec_data = len(dec_data)

                        if len_dec_data == 0:
                            output = int_data + "元整"
                        elif len_dec_data == 1:
                            raise ValueError(f"异常输出：{dec_data}")
                        elif len_dec_data == 2:
                            if dec_data[1] != "零":
                                if int_data == "零":
                                    output = dec_data[1] + "角"
                                else:
                                    output = int_data + "元" + dec_data[1] + "角"
                            else:
                                output = int_data + "元整"
                        else:
                            if dec_data[1] != "零":
                                if dec_data[2] != "零":
                                    if int_data == "零":
                                        output = dec_data[1] + "角" + dec_data[2] + "分"
                                    else:
                                        output = int_data + "元" + dec_data[1] + "角" + dec_data[2] + "分"
                                else:
                                    if int_data == "零":
                                        output = dec_data[1] + "角"
                                    else:
                                        output = int_data + "元" + dec_data[1] + "角"
                            else:
                                if dec_data[2] != "零":
                                    if int_data == "零":
                                        output = dec_data[2] + "分"
                                    else:
                                        output = int_data + "元" + "零" + dec_data[2] + "分"
                                else:
                                    output = int_data + "元整"
                    else:
                        output = self.__integer_convert(integer_data, mode) + self.__decimal_convert(decimal_data, mode)
                else:
                    raise ValueError(f"输入格式错误：{inputs}！")
        else:
            raise ValueError("输入数据为空！")

        return sign + output

    def __direct_convert(self, inputs: str) -> str:
        _output = ""
        for d in inputs:
            if d == ".":
                _output += "点"
            else:
                _output += self.number_low[int(d)]
        return _output

    @staticmethod
    def __number_to_string(number_data: Union[int, float]) -> str:
        # 小数处理：python 会自动把 0.00005 转化成 5e-05，因此 str(0.00005) != "0.00005"
        string_data = format(Decimal(str(number_data)), "f")
        return string_data

    def __check_inputs_is_valid(self, check_data: str) -> None:
        # 检查输入数据是否在规定的字典中
        all_check_keys = self.all_num + ".-"
        for data in check_data:
            if data not in all_check_keys:
                raise ValueError(f"输入的数据不在转化范围内：{data}！")

    def __integer_convert(self, integer_data: str, mode: str) -> str:
        if mode == "low":
            numeral_list = NUMBER_LOW_AN2CN
            unit_list = UNIT_LOW_ORDER_AN2CN
        elif mode == "up":
            numeral_list = NUMBER_UP_AN2CN
            unit_list = UNIT_UP_ORDER_AN2CN
        else:
            raise ValueError(f"error mode: {mode}")

        # 去除前面的 0，比如 007 => 7
        integer_data = str(int(integer_data))

        len_integer_data = len(integer_data)
        if len_integer_data > len(unit_list):
            raise ValueError(f"超出数据范围，最长支持 {len(unit_list)} 位")

        output_an = ""
        for i, d in enumerate(integer_data):
            if int(d):
                output_an += numeral_list[int(d)] + unit_list[len_integer_data - i - 1]
            else:
                if not (len_integer_data - i - 1) % 4:
                    output_an += numeral_list[int(d)] + unit_list[len_integer_data - i - 1]

                if i > 0 and not output_an[-1] == "零":
                    output_an += numeral_list[int(d)]

        output_an = output_an.replace("零零", "零").replace("零万", "万").replace("零亿", "亿").replace("亿万", "亿") \
            .strip("零")
        output_an = re.sub(r"([万亿])零([一二三四五六七八九壹贰叁肆伍陆柒捌玖][千仟])", r"\1\2", output_an)

        # 解决「一十几」问题
        if output_an[:2] in ["一十"]:
            output_an = output_an[1:]

        # 0 - 1 之间的小数
        if not output_an:
            output_an = "零"

        return output_an

    def __decimal_convert(self, decimal_data: str, o_mode: str) -> str:
        len_decimal_data = len(decimal_data)

        if len_decimal_data > 16:
            warn(f"注意：小数部分长度为 {len_decimal_data} ，将自动截取前 16 位有效精度！")
            decimal_data = decimal_data[:16]

        if len_decimal_data:
            output_an = "点"
        else:
            output_an = ""

        if o_mode == "low":
            numeral_list = NUMBER_LOW_AN2CN
        elif o_mode == "up":
            numeral_list = NUMBER_UP_AN2CN
        else:
            raise ValueError(f"error mode: {o_mode}")

        for data in decimal_data:
            output_an += numeral_list[int(data)]
        return output_an


class Cn2An(object):
    def __init__(self) -> None:
        self.all_num = "".join(list(NUMBER_CN2AN.keys()))
        self.all_unit = "".join(list(UNIT_CN2AN.keys()))
        self.strict_cn_number = STRICT_CN_NUMBER
        self.normal_cn_number = NORMAL_CN_NUMBER
        self.check_key_dict = {
            "strict": "".join(self.strict_cn_number.values()) + "点负",
            "normal": "".join(self.normal_cn_number.values()) + "点负",
            "smart": "".join(self.normal_cn_number.values()) + "点负" + "01234567890.-"
        }
        self.pattern_dict = self.__get_pattern()
        self.ac = An2Cn()
        self.mode_list = ["strict", "normal", "smart", "direct"]
        self.yjf_pattern = re.compile(fr"^.*?[元圆][{self.all_num}]角([{self.all_num}]分)?$")
        self.pattern1 = re.compile(fr"^-?\d+(\.\d+)?[{self.all_unit}]?$")
        self.ptn_all_num = re.compile(f"^[{self.all_num}]+$")
        # 可选的十位用于兼容「十一万三」这样的口语数词。
        self.ptn_speaking_mode = re.compile(f"^([{self.all_num}]{{0,2}}[{self.all_unit}])+[{self.all_num}]$")
        self.ptn_big_unit_missing_zero = re.compile(fr"([万亿])([{self.all_num}][十拾百佰])")
        self.ptn_thousand_missing_zero = re.compile(fr"([千仟])([{self.all_num}]?[十拾])")
        self.ptn_unit_missing_one = re.compile(r"([百佰])([十拾])")
        self.ptn_zero_before_thousand = re.compile(fr"(万)零(?=[{self.all_num}][千仟])")

    def cn2an(self, inputs: Union[str, int, float] = None, mode: str = "strict") -> Union[float, int, str]:
        """中文数字转阿拉伯数字

        :param inputs: 中文数字、阿拉伯数字、中文数字和阿拉伯数字
        :param mode: strict 严格，normal 正常，smart 智能，direct 直接转化
        :return: 阿拉伯数字
        """
        if inputs is not None and inputs != "":
            if mode not in self.mode_list:
                raise ValueError(f"mode 仅支持 {str(self.mode_list)} ！")

            # 将数字转化为字符串
            if not isinstance(inputs, str):
                inputs = str(inputs)

            # 数据预处理：
            # 1. 繁体转简体
            # 2. 全角转半角
            inputs = _normalize_numerals(inputs)

            if mode == "direct":
                return self.__direct_convert_to_string(inputs)

            # 特殊转化 廿
            inputs = inputs.replace("廿", "二十")

            # 检查输入数据是否有效
            sign, integer_data, decimal_data, is_all_num = self.__check_input_data_is_valid(inputs, mode)

            # smart 下的特殊情况
            if sign == 0:
                return integer_data
            else:
                if not is_all_num:
                    if decimal_data is None:
                        output = self.__integer_convert(integer_data)
                    else:
                        output = self.__integer_convert(integer_data) + self.__decimal_convert(decimal_data)
                        # 按小数位数舍入，避免浮点加法产生尾数误差。
                        output = round(output, len(decimal_data))
                else:
                    if decimal_data is None:
                        output = self.__direct_convert(integer_data)
                    else:
                        output = self.__direct_convert(integer_data) + self.__decimal_convert(decimal_data)
                        # 按小数位数舍入，避免浮点加法产生尾数误差。
                        output = round(output, len(decimal_data))
        else:
            raise ValueError("输入数据为空！")

        return sign * output

    def __get_pattern(self) -> dict:
        # 整数严格检查
        _0 = "[零]"
        _1_9 = "[一二三四五六七八九]"
        _10_99 = f"{_1_9}?[十]{_1_9}?"
        _10_99_with_one = f"{_1_9}[十]{_1_9}?"
        _1_99 = f"({_10_99}|{_1_9})"
        _100_999 = f"({_1_9}[百]([零]{_1_9})?|{_1_9}[百]{_10_99_with_one})"
        _1_999 = f"({_100_999}|{_1_99})"
        _1000_9999 = f"({_1_9}[千]([零]{_1_99})?|{_1_9}[千]{_100_999})"
        _1_9999 = f"({_1000_9999}|{_1_999})"
        _10000_99999999 = f"({_1_9999}[万]([零]{_1_999})?|{_1_9999}[万]{_1000_9999})"
        _1_99999999 = f"({_10000_99999999}|{_1_9999})"
        _100000000_9999999999999999 = f"({_1_99999999}[亿]([零]{_1_99999999})?|{_1_99999999}[亿]{_10000_99999999})"
        _1_9999999999999999 = f"({_100000000_9999999999999999}|{_1_99999999})"
        str_int_pattern = f"^({_0}|{_1_9999999999999999})$"
        nor_int_pattern = f"^({_0}|{_1_9999999999999999})$"

        str_dec_pattern = "^[零一二三四五六七八九]{0,15}[一二三四五六七八九]$"
        nor_dec_pattern = "^[零一二三四五六七八九]{0,16}$"

        for str_num in self.strict_cn_number.keys():
            str_int_pattern = str_int_pattern.replace(str_num, self.strict_cn_number[str_num])
            str_dec_pattern = str_dec_pattern.replace(str_num, self.strict_cn_number[str_num])
        for nor_num in self.normal_cn_number.keys():
            nor_int_pattern = nor_int_pattern.replace(nor_num, self.normal_cn_number[nor_num])
            nor_dec_pattern = nor_dec_pattern.replace(nor_num, self.normal_cn_number[nor_num])

        pattern_dict = {
            "strict": {
                "int": re.compile(str_int_pattern),
                "dec": re.compile(str_dec_pattern)
            },
            "normal": {
                "int": re.compile(nor_int_pattern),
                "dec": re.compile(nor_dec_pattern)
            }
        }
        return pattern_dict

    def __copy_num(self, num):
        cn_num = ""
        for n in num:
            cn_num += NUMBER_LOW_AN2CN[int(n)]
        return cn_num

    def __smart_number_convert(self, num: str) -> str:
        if len(num) > 1 and num[0] == "0":
            return self.__copy_num(num)
        return self.ac.an2cn(num)

    def __normalize_integer_data(self, integer_data: str) -> str:
        # 转换器自身可能产生「十万零一千」，回读时也应接受。
        integer_data = self.ptn_zero_before_thousand.sub(r"\1", integer_data)
        integer_data = self.ptn_big_unit_missing_zero.sub(r"\1零\2", integer_data)
        integer_data = self.ptn_thousand_missing_zero.sub(r"\1零\2", integer_data)
        integer_data = self.ptn_unit_missing_one.sub(r"\1一\2", integer_data)
        integer_data = integer_data.replace("零十", "零一十").replace("零拾", "零一拾")
        return integer_data

    def __check_input_data_is_valid(self, check_data: str, mode: str) -> (int, str, str, bool):
        # 去除 元整、圆整、元正、圆正
        stop_words = ["元整", "圆整", "元正", "圆正"]
        for word in stop_words:
            if check_data[-2:] == word:
                check_data = check_data[:-2]

        if not check_data:
            raise ValueError("输入数据为空！")

        # 去除 元、圆
        if mode != "strict":
            normal_stop_words = ["圆", "元"]
            for word in normal_stop_words:
                if check_data[-1] == word:
                    check_data = check_data[:-1]

        if not check_data:
            raise ValueError("输入数据为空！")

        # 处理元角分
        result = self.yjf_pattern.search(check_data)
        if result:
            check_data = check_data.replace("元", "点").replace("圆", "点").replace("角", "").replace("分", "")

        # 处理特殊问法：一千零十一 一万零百一十一
        if "零十" in check_data:
            check_data = check_data.replace("零十", "零一十")
        if "零百" in check_data:
            check_data = check_data.replace("零百", "零一百")

        for data in check_data:
            if data not in self.check_key_dict[mode]:
                raise ValueError(f"当前为{mode}模式，输入的数据不在转化范围内：{data}！")

        # 确定正负号
        if check_data[0] == "负":
            check_data = check_data[1:]
            sign = -1
            if not check_data:
                raise ValueError("输入数据为空！")
        else:
            sign = 1

        if "点" in check_data:
            split_data = check_data.split("点")
            if len(split_data) == 2:
                integer_data, decimal_data = split_data
                # 将 smart 模式中的阿拉伯数字转化成中文数字
                if mode == "smart":
                    integer_data = re.sub(r"\d+", lambda x: self.ac.an2cn(x.group()), integer_data)
                    decimal_data = re.sub(r"\d+", lambda x: self.__copy_num(x.group()), decimal_data)
                    mode = "normal"
            else:
                raise ValueError("数据中包含不止一个点！")
        else:
            integer_data = check_data
            decimal_data = None
            # 将 smart 模式中的阿拉伯数字转化成中文数字
            if mode == "smart":
                # 10.1万 10.1
                result1 = self.pattern1.search(integer_data)
                if result1:
                    if result1.group() == integer_data:
                        if integer_data[-1] in UNIT_CN2AN.keys():
                            output = int(Decimal(integer_data[:-1]) * UNIT_CN2AN[integer_data[-1]])
                        else:
                            output = float(integer_data)
                        return 0, output, None, None

                integer_data = re.sub(r"\d+", lambda x: self.__smart_number_convert(x.group()), integer_data)
                mode = "normal"

        if mode == "normal":
            integer_data = self.__normalize_integer_data(integer_data)

        result_int = self.pattern_dict[mode]["int"].search(integer_data)
        if result_int:
            if result_int.group() == integer_data:
                if decimal_data is not None:
                    result_dec = self.pattern_dict[mode]["dec"].search(decimal_data)
                    if result_dec:
                        if result_dec.group() == decimal_data:
                            return sign, integer_data, decimal_data, False
                else:
                    return sign, integer_data, decimal_data, False
        else:
            if mode == "strict":
                raise ValueError(f"不符合格式的数据：{integer_data}")
            elif mode == "normal":
                # 纯数模式：一二三
                result_all_num = self.ptn_all_num.search(integer_data)
                if result_all_num:
                    if result_all_num.group() == integer_data:
                        if decimal_data is not None:
                            result_dec = self.pattern_dict[mode]["dec"].search(decimal_data)
                            if result_dec:
                                if result_dec.group() == decimal_data:
                                    return sign, integer_data, decimal_data, True
                        else:
                            return sign, integer_data, decimal_data, True

                # 口语模式：一万二，两千三，三百四，十三万六，一百二十五万三
                result_speaking_mode = self.ptn_speaking_mode.search(integer_data)
                if len(integer_data) >= 3 and result_speaking_mode and result_speaking_mode.group() == integer_data:
                    # 至少三个字符才能匹配口语模式，再取最后一个单位。
                    last_unit = result_speaking_mode.groups()[-1][-1]
                    _unit = UNIT_LOW_AN2CN[UNIT_CN2AN[last_unit] // 10]
                    integer_data = integer_data + _unit
                    if decimal_data is not None:
                        result_dec = self.pattern_dict[mode]["dec"].search(decimal_data)
                        if result_dec:
                            if result_dec.group() == decimal_data:
                                return sign, integer_data, decimal_data, False
                    else:
                        return sign, integer_data, decimal_data, False

        raise ValueError(f"不符合格式的数据：{check_data}")

    def __integer_convert(self, integer_data: str) -> int:
        # 核心
        output_integer = 0
        unit = 1
        ten_thousand_unit = 1
        for index, cn_num in enumerate(reversed(integer_data)):
            # 数值
            if cn_num in NUMBER_CN2AN:
                num = NUMBER_CN2AN[cn_num]
                output_integer += num * unit
            # 单位
            elif cn_num in UNIT_CN2AN:
                unit = UNIT_CN2AN[cn_num]
                # 判断出万、亿、万亿
                if unit % 10000 == 0:
                    # 万 亿
                    if unit > ten_thousand_unit:
                        ten_thousand_unit = unit
                    # 万亿
                    else:
                        ten_thousand_unit = unit * ten_thousand_unit
                        unit = ten_thousand_unit

                if unit < ten_thousand_unit:
                    unit = unit * ten_thousand_unit

                if index == len(integer_data) - 1:
                    output_integer += unit
            else:
                raise ValueError(f"{cn_num} 不在转化范围内")

        return int(output_integer)

    def __decimal_convert(self, decimal_data: str) -> float:
        len_decimal_data = len(decimal_data)

        if len_decimal_data > 16:
            warn(f"注意：小数部分长度为 {len_decimal_data} ，将自动截取前 16 位有效精度！")
            decimal_data = decimal_data[:16]
            len_decimal_data = 16

        output_decimal = 0
        for index in range(len(decimal_data) - 1, -1, -1):
            unit_key = NUMBER_CN2AN[decimal_data[index]]
            output_decimal += unit_key * 10 ** -(index + 1)

        # 处理精度溢出问题
        output_decimal = round(output_decimal, len_decimal_data)

        return output_decimal

    def __direct_convert(self, data: str) -> int:
        output_data = 0
        for index in range(len(data) - 1, -1, -1):
            unit_key = NUMBER_CN2AN[data[index]]
            output_data += unit_key * 10 ** (len(data) - index - 1)

        return output_data

    def __direct_convert_to_string(self, data: str) -> str:
        if data[0] in "负-":
            sign = "-"
            data = data[1:]
            if not data:
                raise ValueError("输入数据为空！")
        else:
            sign = ""

        if data.count("点") + data.count(".") > 1:
            raise ValueError("数据中包含不止一个点！")

        output_data = ""
        for index, cn_num in enumerate(data):
            if cn_num in ["点", "."]:
                if index == 0 or index == len(data) - 1:
                    raise ValueError(f"不符合格式的数据：{data}")
                output_data += "."
            elif cn_num in NUMBER_CN2AN:
                output_data += str(NUMBER_CN2AN[cn_num])
            elif cn_num in "0123456789":
                output_data += cn_num
            else:
                raise ValueError(f"当前为direct模式，输入的数据不在转化范围内：{cn_num}！")

        return sign + output_data


cn2an = Cn2An().cn2an
an2cn = An2Cn().an2cn


# 仅规范化匹配副本：精确有理数处理数值，保留原文区间。
# 不猜概数、不改变送审原文；计量单位仅在明确数量后换算。
_DIGITS = dict(zip('零〇一二两三四五六七八九', '001223456789'))
_DIGITS.update(dict(zip('壹贰貳叁參肆伍陆陸柒捌玖', '122334566789')))
_DIGITS.update({'兩': '2', '幺': '1'})
_NUMBER_CHARS = '0-9零〇一二两兩三四五六七八九十百千万萬亿億壹贰貳叁參肆伍陆陸柒捌玖拾佰仟廿幺'
_NUMERAL = rf'[{_NUMBER_CHARS}]+'
_DECIMAL_DIGITS = r'[0-9零〇一二两兩三四五六七八九壹贰貳叁參肆伍陆陸柒捌玖幺]+'
_THOUSANDS = r'[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?'
_MAGNITUDE = '[十百千万萬亿億]'
_SCIENTIFIC = r'(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)e[+\-]?[0-9]+'
_UNSIGNED = rf'(?:{_THOUSANDS}{_MAGNITUDE}?|{_SCIENTIFIC}|{_NUMERAL}(?:[点.]{_DECIMAL_DIGITS}{_MAGNITUDE}?)?|[点.]{_DECIMAL_DIGITS})'
_SIGN = r'[+负負\-]?'
_NUMBER = rf'{_SIGN}{_UNSIGNED}'
_FRACTION = rf'(?:{_SIGN}{_NUMERAL}分之{_NUMBER}|{_NUMBER}/{_UNSIGNED})'
_VALUE = rf'(?:{_FRACTION}|{_NUMBER}|半)'
_UNITS = {
    '毫克': ('毫克', Fraction(1)), 'mg': ('毫克', Fraction(1)),
    '微克': ('毫克', Fraction(1, 1000)), 'μg': ('毫克', Fraction(1, 1000)),
    'ug': ('毫克', Fraction(1, 1000)), 'mcg': ('毫克', Fraction(1, 1000)),
    '克': ('毫克', Fraction(1000)), 'g': ('毫克', Fraction(1000)),
    '公斤': ('毫克', Fraction(1000000)), '千克': ('毫克', Fraction(1000000)), 'kg': ('毫克', Fraction(1000000)),
    '毫升': ('毫升', Fraction(1)), 'ml': ('毫升', Fraction(1)),
    '升': ('毫升', Fraction(1000)), 'l': ('毫升', Fraction(1000)),
    '毫米': ('毫米', Fraction(1)), 'mm': ('毫米', Fraction(1)),
    '厘米': ('毫米', Fraction(10)), 'cm': ('毫米', Fraction(10)),
    '米': ('毫米', Fraction(1000)), 'm': ('毫米', Fraction(1000)),
    '块钱': ('元', Fraction(1)), '块': ('元', Fraction(1)), '元钱': ('元', Fraction(1)),
    '元': ('元', Fraction(1)), '圆': ('元', Fraction(1)), '圓': ('元', Fraction(1)),
    'rmb': ('元', Fraction(1)), 'cny': ('元', Fraction(1)), '%': ('%', Fraction(1)),
    '角钱': ('元', Fraction(1, 10)), '毛钱': ('元', Fraction(1, 10)), '分钱': ('元', Fraction(1, 100)),
}
_COUNT_UNITS = '个 份 瓶 粒 片 袋 盒 本 支 包 件 套 双 组 次 天 年 月 日 岁 届 倍 种 项 大 篇 步 秒 分 分钟 小时'.split()
for _unit in _COUNT_UNITS:
    _UNITS[_unit] = (_unit, Fraction(1))
_UNIT_NAMES = sorted(_UNITS, key=len, reverse=True)
_UNIT_PATTERN = '|'.join('分(?!之)' if u == '分' else re.escape(u) for u in _UNIT_NAMES)
_PRICE_CONTINUATION = '|'.join('包(?!邮)' if u == '包' else re.escape(u) for u in _UNIT_NAMES)
_RANGE = rf'{_VALUE}\s*(?:{_UNIT_PATTERN})?\s*[-~～—–至到]\s*{_VALUE}\s*(?:{_UNIT_PATTERN})?'
_TOKENS = re.compile(
    rf'(?P<range>{_RANGE})'
    rf'|(?P<approx>(?:[几数]{_NUMERAL}|{_NUMERAL}[几多余來来](?:左右)?|{_NUMERAL}左右))'
    rf'|(?P<percent>{_SIGN}百分之\s*{_VALUE})'
    rf'|(?P<money>{_NUMBER}\s*(?:元|圆|圓|块钱|块)\s*{_UNSIGNED}(?:角|毛|分)(?:\s*{_UNSIGNED}分)?)'
    rf'|(?P<price>{_NUMBER}\s*(?:元|圆|圓|块钱|块)\s*{_DECIMAL_DIGITS}(?![{_NUMBER_CHARS}]|\s*(?:{_PRICE_CONTINUATION})))'
    rf'|(?P<currency>{_SIGN}[¥￥]\s*{_NUMBER})'
    rf'|(?P<quantity>{_VALUE}\s*(?:{_UNIT_PATTERN}))(?![a-z])'
    rf'|(?P<fraction>{_FRACTION})'
    rf'|(?P<number>{_NUMBER})'
    rf'|(?P<unit>(?<![a-z])(?:{_UNIT_PATTERN}))(?![a-z])')


def _integer(token: str) -> int:
    if re.fullmatch(r'[0-9]+', token):
        return int(token)
    # cn2an 的混合模式接受阿拉伯/中文数词；这里不接收浮点返回值。
    try:
        value = cn2an(token.replace('幺', '一'), 'smart')
    except KeyError as error:
        # smart 模式的畸形混合数词也可能触发库内单位表查找异常。
        raise ValueError('数词格式无法确定') from error
    if isinstance(value, float):
        raise ValueError('数词不是精确整数')
    return value


def _value(token: str) -> Fraction:
    token = token.replace(' ', '').replace(',', '').replace('負', '负')
    if not token or len(token) > 128:
        raise ValueError('数词过长或为空')
    sign = -1 if token.startswith(('-', '负')) else 1
    token = token.lstrip('+-负')
    if token == '半':
        return Fraction(sign, 2)
    if re.fullmatch(_SCIENTIFIC, token):
        if abs(int(token.split('e')[1])) > 128:
            raise ValueError('科学记数指数过大')
        return sign * Fraction(Decimal(token))
    if '分之' in token:
        denominator, numerator = token.split('分之', 1)
        divisor = {'十': 10, '百': 100, '千': 1000, '万': 10000, '萬': 10000, '亿': 100000000, '億': 100000000}.get(denominator)
        return sign * _value(numerator) / (divisor if divisor else _value(denominator))
    if '/' in token:
        numerator, denominator = token.split('/', 1)
        return sign * _value(numerator) / _value(denominator)
    magnitude = {'十': 10, '百': 100, '千': 1000, '万': 10000, '萬': 10000, '亿': 100000000, '億': 100000000}
    arabic_scaled = re.fullmatch(rf'([0-9]+)({_MAGNITUDE})', token)
    if arabic_scaled:
        return sign * Fraction(int(arabic_scaled[1])) * magnitude[arabic_scaled[2]]
    multiplier = 1
    if re.search(r'[点.]', token) and token[-1:] in ('十', '百', '千', '万', '萬', '亿', '億'):
        multiplier = magnitude[token[-1]]
        token = token[:-1]
    parts = re.split(r'[点.]', token)
    if len(parts) > 2:
        raise ValueError('数词含多个小数点')
    integer = _integer(parts[0]) if parts[0] else 0
    result = Fraction(integer)
    if len(parts) == 2:
        fraction = ''.join(_DIGITS.get(c, c) for c in parts[1])
        if not fraction or not fraction.isascii() or not fraction.isdigit():
            raise ValueError('小数位无效')
        result += Fraction(int(fraction), 10 ** len(fraction))
    return sign * result * multiplier


def _canonical(value: Fraction) -> str:
    denominator = value.denominator
    for factor in (2, 5):
        while denominator % factor == 0:
            denominator //= factor
    if denominator != 1:
        return f'{value.numerator}/{value.denominator}'
    with localcontext() as context:
        context.prec = max(128, len(str(abs(value.numerator))) + len(str(value.denominator)) + 8)
        result = format(Decimal(value.numerator) / Decimal(value.denominator), 'f')
    return result.rstrip('0').rstrip('.') if '.' in result else result


def _money(raw: str, colloquial: bool) -> str:
    whole, tail = re.split(r'\s*(?:元|圆|圓|块钱|块)\s*', raw, maxsplit=1)
    sign = -1 if whole.startswith(('-', '负', '負')) else 1
    amount = abs(_value(whole))
    if colloquial:
        digits = ''.join(_DIGITS.get(c, c) for c in tail)
        if not digits.isascii() or not digits.isdigit() or len(digits) > 2:
            raise ValueError('价格小数位无效')
        amount += Fraction(int(digits), 10 ** len(digits))
    else:
        for numeral, unit in re.findall(rf'({_UNSIGNED})\s*(角|毛|分)', tail):
            amount += _value(numeral) / (100 if unit == '分' else 10)
    return _canonical(sign * amount) + '元'


def _range(raw: str) -> str:
    parts = re.fullmatch(rf'({_VALUE}\s*(?:{_UNIT_PATTERN})?)\s*[-~～—–至到]\s*({_VALUE}\s*(?:{_UNIT_PATTERN})?)', raw)
    components = []
    for part in parts.groups():
        unit = re.search(rf'({_UNIT_PATTERN})$', part.strip())
        if unit:
            name, scale = _UNITS[unit.group()]
            components.append((_value(part.strip()[:-len(unit.group())].strip()), name, scale))
        else:
            components.append((_value(part.strip()), None, None))
    first, last = components
    if not first[1] and not last[1]:
        return raw  # 裸日期/编号不猜成计量范围，但仍绑定两端，禁止截出单个数。
    if first[1] and last[1] and first[1] != last[1]:
        raise ValueError('范围两端单位不同')
    name = first[1] or last[1]
    left = first[0] * (first[2] or last[2])
    right = last[0] * (last[2] or first[2])
    return _canonical(left) + '~' + _canonical(right) + name


def _token_value(token: re.Match, text: str) -> str:
    raw, kind = token.group(), token.lastgroup
    if kind in ('number', 'quantity', 'range') and token.start() and text[token.start() - 1].isascii() and text[token.start() - 1].isalpha():
        return raw  # B12、SKU300mg 等紧贴字母的裸型号只作字面匹配。
    if kind == 'range':
        return _range(raw)
    if kind == 'approx':
        return raw
    if kind in ('money', 'price'):
        return _money(raw, kind == 'price')
    if kind == 'percent':
        before, after = re.split(r'百分之\s*', raw, maxsplit=1)
        return _canonical((-1 if before in ('-', '负', '負') else 1) * _value(after)) + '%'
    if kind == 'currency':
        before, after = re.split(r'[¥￥]\s*', raw, maxsplit=1)
        if before and after[:1] in ('-', '+', '负', '負'):
            raise ValueError('价格含重复正负号')
        sign = -1 if before in ('-', '负', '負') else 1
        return _canonical(sign * _value(after)) + '元'
    if kind == 'quantity':
        unit = re.search(rf'({_UNIT_PATTERN})$', raw).group()
        value = _value(raw[:-len(unit)].strip())
        name, scale = _UNITS[unit]
        return _canonical(value * scale) + name
    if kind == 'unit':
        # 没有明确数量，只统一单位别名，不能凭单位一词做量纲换算。
        return {'g': '克', 'kg': '千克', '公斤': '千克', 'l': '升', 'cm': '厘米', 'm': '米',
                'ug': '微克', 'μg': '微克', 'mcg': '微克', '升': '升', '米': '米', '克': '克'}.get(raw, _UNITS[raw][0])
    if kind == 'number' and raw in _DIGITS:
        preceding = text[token.start() - 1:token.start()] if token.start() else ''
        following = text[token.end():token.end() + 1]
        if preceding != '第' and (preceding and '\u4e00' <= preceding <= '\u9fff' or following and '\u4e00' <= following <= '\u9fff'):
            return raw  # 不把「统一、一样、一起」中的一改为数值。
    if kind == 'number' and re.fullmatch(r'[0-9零〇一二两兩三四五六七八九]+', raw):
        digits = ''.join(_DIGITS.get(c, c) for c in raw)
        if digits.startswith('0') and len(digits) > 1:
            return digits  # 裸编号保留前导零；明确数量仍按数值处理。
    return _canonical(_value(raw))


def normalize_with_offsets(text: str) -> tuple[str, list[tuple[int, int]]]:
    """规范化数值匹配副本，同时映射到未改动的原文区间。"""
    folded, positions = [], []
    for i, char in enumerate(text):
        for value in unicodedata.normalize('NFKC', char).lower():
            folded.append('-' if value == '−' else value)
            positions.append((i, i + 1))
    raw = ''.join(folded)
    result, offsets = [], []
    cursor = 0
    while cursor < len(raw):
        token = _TOKENS.match(raw, cursor)
        if token and raw[cursor:cursor + 1] in ('-', '+') and cursor and raw[cursor - 1].isdigit():
            token = None  # 1-2 是范围，不把第二端读成负数。
        end = token.end() if token else cursor + 1
        value = token.group() if token else raw[cursor]
        if token:
            try:
                value = _token_value(token, raw)
            except (ValueError, InvalidOperation, ZeroDivisionError, OverflowError):
                pass  # 无法确定时保留原词，不退回部分数词猜数值。
        for char in value:
            if char.isalnum() or char in '.%+-/~':
                if char == '.' and not token:
                    continue
                result.append(char)
                offsets.append((positions[cursor][0], positions[end - 1][1]))
        cursor = end
    return ''.join(result), offsets


def short_quantity(norm: str) -> bool:
    """短价格/含量也有信息；不为「1个、1份」等泛计数放宽短句门槛。"""
    return bool(re.fullmatch(r'[+\-]?[0-9]+(?:\.[0-9]+|/[0-9]+)?(?:毫克|毫升|毫米|元|%)', norm))


def numeric_separator(text: str, i: int) -> bool:
    """分句时不拆开数词小数和规范的阿拉伯千分位。"""
    if text[i] == '.':
        before = text[i - 1:i] if i else ''
        after = text[i + 1:i + 2]
        return bool(after and (after.isdigit() or after in _DIGITS) and
                    (not before or before.isdigit() or before in _NUMBER_CHARS or not before.isalnum()))
    if text[i] in (',', '，') and i and text[i - 1].isdigit():
        before = unicodedata.normalize('NFKC', text[:i])
        after = unicodedata.normalize('NFKC', text[i + 1:])
        return bool(re.search(r'(?<![0-9])[0-9]{1,3}(?:,[0-9]{3})*$', before)
                    and re.match(r'[0-9]{3}(?![0-9])', after))
    return False
