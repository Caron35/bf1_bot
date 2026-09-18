# game_controller.py
import logging
import subprocess
import time
from pathlib import Path

import psutil

log = logging.getLogger("游戏控制")


class GameController:
    def __init__(
        self,
        executable: Path,
        process_name: str,
    ) -> None:
        self._executable = executable
        self._process_name = process_name

    def launch_game(self) -> bool:
        """启动游戏。"""
        if not self._executable.is_file():
            log.error("游戏可执行文件不存在：%s", self._executable)
            return False

        try:
            subprocess.Popen(
                [str(self._executable)],
                cwd=str(self._executable.parent),
            )
            log.info("已调用游戏启动函数：%s", self._executable)
            return True

        except OSError as error:
            log.exception("启动游戏失败：%s", error)
            return False

    def start_game(self) -> bool:
        """兼容旧命名，实际仍然调用 launch_game。"""
        return self.launch_game()

    def terminate_game(self, wait_seconds: float = 0.0) -> bool:
        """结束游戏进程。"""
        terminated = False
        target_name = self._process_name.lower()

        for process in psutil.process_iter(["name", "pid"]):
            try:
                name = process.info.get("name")
                if not name:
                    continue
                if name.lower() != target_name:
                    continue

                process.terminate()
                terminated = True
                log.warning("已请求关闭游戏进程：PID=%s，名称=%s", process.pid, name)

            except psutil.NoSuchProcess:
                continue
            except psutil.AccessDenied:
                log.error("无权限关闭游戏进程。请尝试以管理员权限运行程序。")
            except psutil.Error as error:
                log.warning("关闭游戏进程失败：%s", error)

        if wait_seconds > 0:
            time.sleep(wait_seconds)

        return terminated

    def click_position(
        self,
        x: int,
        y: int,
        button: str = "left",
        hold_time: float = 0.06,
    ) -> bool:
        """移动到屏幕坐标，按下鼠标，等待后抬起。"""
        mouse_is_down = False

        try:
            import pyautogui

            x = int(x)
            y = int(y)
            hold_time = float(hold_time)

            if hold_time < 0:
                raise ValueError(f"hold_time 不能小于 0：{hold_time}")

            pyautogui.moveTo(x, y)
            pyautogui.mouseDown(button=button)
            mouse_is_down = True

            time.sleep(hold_time)

            pyautogui.mouseUp(button=button)
            mouse_is_down = False

            log.info("已完成鼠标点击：坐标=(%d, %d)，按钮=%s，按住时间=%.3f 秒", x, y, button, hold_time)
            return True

        except ImportError:
            log.error("点击操作需要安装 pyautogui：pip install pyautogui")
            return False
        except Exception as error:
            log.exception("点击屏幕坐标失败：坐标=(%s, %s)，按钮=%s，错误=%s", x, y, button, error)
            return False
        finally:
            if mouse_is_down:
                try:
                    import pyautogui
                    pyautogui.mouseUp(button=button)
                    log.warning("点击过程中发生异常，已强制抬起鼠标：按钮=%s", button)
                except Exception as release_error:
                    log.exception("强制抬起鼠标失败：按钮=%s，错误=%s", button, release_error)

    def _get_game_window_hwnd(self) -> int | None:
        """返回游戏窗口句柄；找不到或缺少 pywin32 时返回 None。"""
        import config
        try:
            import win32gui
        except ImportError:
            return None

        window_title = getattr(config, "GAME_WINDOW_TITLE", "Battlefield™ 1")
        hwnd = win32gui.FindWindow(None, window_title)
        return hwnd or None

    def _is_game_window_foreground(self) -> bool:
        """检查游戏窗口是否为当前前台窗口。"""
        try:
            import win32gui
        except ImportError:
            log.warning("未安装 pywin32，跳过前台窗口校验。请 pip install pywin32 以获得更可靠的按键诊断。")
            return True

        hwnd = self._get_game_window_hwnd()
        if not hwnd:
            return False

        return win32gui.GetForegroundWindow() == hwnd

    def bring_to_front(self, window_title: str = "Battlefield™ 1") -> bool:
        """将游戏窗口切换到前台。"""
        try:
            import win32con
            import win32gui

            hwnd = win32gui.FindWindow(None, window_title)
            if not hwnd:
                log.warning("找不到游戏窗口：%s", window_title)
                return False

            win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.SetForegroundWindow(hwnd)
            log.info("已将游戏窗口切换到前台。")
            return True

        except ImportError:
            log.error("窗口控制需要安装 pywin32：pip install pywin32")
            return False
        except Exception as error:
            log.exception("切换游戏窗口到前台失败：%s", error)
            return False

    def focus_game_window(self) -> bool:
        """将游戏窗口切换到前台。"""
        import config
        return self.bring_to_front(
            window_title=getattr(config, "GAME_WINDOW_TITLE", "Battlefield™ 1")
        )

    def press_key(self, key: str, *, focus_game: bool = True) -> bool:
        """按下键盘按键（扫描码模拟，适合 DirectInput 游戏）。"""
        key = str(key or "").strip()
        if not key:
            log.error("按键失败：键名为空")
            return False

        pydi_key = key.lower() if len(key) > 1 else key

        if focus_game:
            if not self.focus_game_window():
                log.error(
                    "按键失败：无法将游戏窗口切换到前台（键=%s）。"
                    "请确认 BF1 已启动且 GAME_WINDOW_TITLE 配置正确；"
                    "脚本与游戏需使用相同的管理员权限级别。",
                    key,
                )
                return False

            time.sleep(0.05)

            if not self._is_game_window_foreground():
                log.error(
                    "按键失败：游戏窗口未处于前台（键=%s）。"
                    "Windows 可能阻止程序抢占焦点，按键不会送达游戏。",
                    key,
                )
                return False

        try:
            import pydirectinput as pydi
        except ImportError:
            log.error("按键失败：未安装 pydirectinput。请执行 pip install pydirectinput")
            return False

        failsafe_backup = pydi.FAILSAFE
        pydi.FAILSAFE = False

        try:
            sent = pydi.press(pydi_key)
        except pydi.FailSafeException as error:
            log.error("按键失败：pydirectinput fail-safe 触发（键=%s）：%s", key, error)
            return False
        except Exception as error:
            log.exception("按键失败：SendInput 异常（键=%s）：%s", key, error)
            return False
        finally:
            pydi.FAILSAFE = failsafe_backup

        if not sent:
            log.error(
                "按键失败：SendInput 扫描码未成功插入输入流（键=%s）。"
                "可能原因：键名不受支持、游戏未接收 DirectInput，或脚本与游戏权限级别不一致。",
                key,
            )
            return False

        log.info("已按键（扫描码）：%s", key)
        return True

    def kill_process_by_name(self, process_names: list[str]) -> bool:
        """根据进程名结束进程。"""
        target_names = {name.lower() for name in process_names}
        killed = False

        for process in psutil.process_iter(["name", "pid"]):
            try:
                name = process.info.get("name")
                if not name:
                    continue
                if name.lower() not in target_names:
                    continue

                process.terminate()
                killed = True
                log.warning("已请求关闭进程：%s，PID=%s", name, process.pid)

            except psutil.NoSuchProcess:
                continue
            except psutil.AccessDenied:
                log.error("无权限关闭进程：%s", process.info.get("name"))
            except psutil.Error as error:
                log.warning("关闭进程失败：%s", error)

        return killed

    def kill_ea(self) -> bool:
        """关闭 EA 相关进程。"""
        import config
        process_names = getattr(
            config,
            "EA_PROCESS_NAMES",
            ["EADesktop.exe", "EALauncher.exe", "Origin.exe"],
        )
        return self.kill_process_by_name(process_names)

    def select_next_player(self) -> bool:
        """点击指定坐标切换下一名观战玩家。"""
        import config
        coords = getattr(config, "NEXT_PLAYER_COORDS", (1409, 116))

        if not isinstance(coords, (tuple, list)) or len(coords) != 2:
            log.error("切换玩家坐标配置无效：%s", coords)
            return False

        try:
            x = int(coords[0])
            y = int(coords[1])
        except (TypeError, ValueError) as error:
            log.error("切换玩家坐标无法转换为整数：%s，错误=%s", coords, error)
            return False

        log.info("准备点击切换下一名观战玩家：坐标=(%d, %d)", x, y)
        return self.click_position(x=x, y=y, button="left", hold_time=0.06)

    def recover_spectator_mode(self) -> None:
        """未知状态下执行通用恢复动作。"""
        import config
        keys = getattr(config, "RECOVER_SPECTATOR_KEYS", ("esc",))
        results: list[bool] = []

        for key in keys:
            results.append(self.press_key(key))

        if all(results):
            log.debug("已执行观战恢复按键：%s", keys)
            return

        log.warning("观战恢复按键未全部成功：%s（结果=%s）", keys, results)

    def restart_game(self) -> bool:
        """关闭游戏并重新启动。"""
        import config
        log.warning("开始重启游戏。")

        terminated = self.terminate_game()
        if not terminated:
            log.warning("重启前没有找到正在运行的游戏进程，将直接尝试启动游戏")

        wait_seconds = max(
            0.0,
            float(getattr(config, "GAME_TERMINATE_WAIT_SECONDS", 3.0)),
        )

        if wait_seconds > 0:
            time.sleep(wait_seconds)

        if getattr(config, "KILL_EA_ON_ERROR", False):
            self.kill_ea()
            time.sleep(2.0)

        return self.launch_game()
