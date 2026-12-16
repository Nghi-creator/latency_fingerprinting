"""Run only inside the pinned fixture container with its own private X server."""

import subprocess
import sys
import time
from tempfile import TemporaryFile

from research.live_probe_control.capture.game_scene import GameScene


def main():
    scene = GameScene(defer_script=True, fixed_seed=True)
    with TemporaryFile() as clip:
        try:
            scene.start()
            time.sleep(4)
            scene.arm_script()
            with subprocess.Popen(  # noqa: S603
                [
                    "/usr/bin/gst-launch-1.0",
                    "-q",
                    "ximagesrc",
                    f"display-name=:{scene.number}",
                    "use-damage=false",
                    "show-pointer=false",
                    "num-buffers=60",
                    "!",
                    "video/x-raw,framerate=30/1,width=640,height=480",
                    "!",
                    "videoconvert",
                    "!",
                    "video/x-raw,format=I420",
                    "!",
                    "fdsink",
                    "fd=1",
                ],
                stdout=clip,
            ) as recorder:
                try:
                    deadline = time.monotonic() + 6
                    while recorder.poll() is None:
                        if time.monotonic() > deadline:
                            raise TimeoutError("isolated capture timeout")
                        scene.tick()
                        time.sleep(0.01)
                finally:
                    if recorder.poll() is None:
                        recorder.kill()
                if recorder.wait() != 0:
                    raise RuntimeError("isolated capture failed")
        finally:
            scene.close()
        clip.seek(0)
        data = clip.read()
    size = 640 * 480 * 3 // 2
    if len(data) != size * 60 or len({data[i : i + size] for i in range(0, len(data), size)}) < 4:
        raise ValueError("incomplete or static game clip")
    sys.stdout.buffer.write(data)


if __name__ == "__main__":
    main()
