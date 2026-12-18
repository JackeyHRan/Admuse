"""口播穿插时的音乐让路：音乐压低、人声抬高，念白才听得清。

口播是原片整句，和歌是两条独立音轨；不对音乐做处理，人声就会跟鼓点、和声糊在一起。
这里统一两处的口径（song_build 出 mix.mp3、build 出成片页面音轨）：
口播窗口内音乐压 DUCK_DB，进出各留一段斜坡；人声按 VOICE_OVER_MUSIC_LU 定在原有音乐响度之上。
"""

DUCK_DB = 12.0            # 口播时音乐压 12 dB：歌还在，但不跟人声抢
DUCK_IN, DUCK_OUT = 0.18, 0.35   # 压下去的斜坡：进得快、回得慢，避免突兀
VOICE_TAIL = 0.20         # 人声尾巴多压一会儿，句尾不跟音乐撞在一起
VOICE_OVER_MUSIC_LU = 4.0  # 人声目标响度 = 同一时段音乐的响度 + 4 LU


def duck_chain(spans):
    """音乐让路的音量链（逗号分隔，可直接接在 -af 或滤镜链里）。

    spans: [(开始秒, 结束秒), …] 口播窗口。窗口内音量降到 10^(-DUCK_DB/20)，
    窗口外保持 1；每个窗口前后各有一段斜坡，避免音量突变。
    """
    depth = round(10 ** (-DUCK_DB / 20), 3)
    out = []
    for t0, t1 in spans:
        a = max(0.0, float(t0) - 0.05)
        b = float(t1) + VOICE_TAIL
        if b <= a:
            continue
        out.append(
            f"volume=eval=frame:volume='if(between(t,{a:.3f},{b:.3f}),"
            f"1-{1 - depth:.3f}*min(1,(t-{a:.3f})/{DUCK_IN})*min(1,({b:.3f}-t)/{DUCK_OUT}),1)'")
    return ','.join(out)
