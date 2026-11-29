"""以一组原子写入提交确定性需求表。"""
from campus_traffic.file_io import atomic_files


def publish_frames(frames):
    frames = tuple(frames)
    with atomic_files([path for path, _ in frames]) as temporary:
        for target, (_, frame) in zip(temporary, frames):
            frame.to_csv(target, index=False, encoding="utf-8-sig")
