# -*- coding: utf-8 -*-
"""
VirtualMonitorTools - 가상 모니터 드라이버 진단 및 원클릭 복구 도구
Developer: 정승찬 (jscsarik)
"""
import os
import sys
import ctypes
import platform
import subprocess
from pathlib import Path

import mss


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def get_app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def find_installer() -> str | None:
    app_dir = get_app_dir()
    candidates = [
        app_dir / "deviceinstaller64.exe",
        app_dir / "VirtualMonitor" / "deviceinstaller64.exe",
        Path(r"C:\정승찬\google-AI-studio\VirtualMonitor\deviceinstaller64.exe"),
        Path(r"C:\Users\정승찬\google-AI-studio\VirtualMonitor\deviceinstaller64.exe"),
        Path(r"C:\IddSampleDriver\deviceinstaller64.exe"),
        Path(r"C:\VirtualDisplayDriver\deviceinstaller64.exe"),
    ]
    for p in candidates:
        if p.is_file():
            return str(p)
    return None


def check_monitors():
    print("\n" + "=" * 60)
    print("  🔍 현재 연결된 디스플레이 / 가상 모니터 진단")
    print("=" * 60)
    print(f"운영체제: {platform.system()} {platform.release()}")
    try:
        with mss.mss() as sct:
            monitors = sct.monitors
            print(f"감지된 모니터 수 (통합화면 포함): {len(monitors)} (실제 모니터 {max(0, len(monitors) - 1)}대)")
            for i, m in enumerate(monitors):
                label = "전체 통합 화면" if i == 0 else f"모니터 #{i}"
                print(f"  - [{label}] {m['width']}x{m['height']} (좌표 left={m['left']}, top={m['top']})")

            if len(monitors) > 3:
                print("\n✅ [정상] 가상 모니터(Index 3 이상)가 정상 인식되고 있습니다!")
            else:
                print("\n⚠️ [참고] 현재 가상 모니터(Index 3)가 감지되지 않았습니다.")
    except Exception as e:
        print(f"[오류] 모니터 진단 실패: {e}")


def run_restore():
    print("\n" + "=" * 60)
    print("  🛠️ 가상 모니터 원클릭 복구 실행")
    print("=" * 60)

    if not is_admin():
        print("[안내] 드라이버 제어를 위해 관리자 권한(UAC)으로 재실행합니다...")
        if getattr(sys, "frozen", False):
            params = "--restore"
            exe = sys.executable
        else:
            params = f'"{os.path.abspath(__file__)}" --restore'
            exe = sys.executable
        ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, None, 1)
        if ret <= 32:
            print("[오류] 관리자 권한 승인이 취소되었거나 실패했습니다.")
            input("\n엔터를 눌러 계속하세요...")
        sys.exit(0)

    installer = find_installer()
    if installer:
        print(f"[탐지] 드라이버 제어 도구 발견: {installer}")
        try:
            res = subprocess.run([installer, "enablevdd"], capture_output=True, text=True)
            if res.stdout:
                print(res.stdout.strip())
            if res.stderr:
                print(res.stderr.strip())
            if res.returncode == 0:
                print("\n✅ [성공] 가상 모니터(VDD)가 성공적으로 활성화되었습니다!")
            else:
                print(f"\n⚠️ 종료 코드 {res.returncode} 반환됨.")
        except Exception as e:
            print(f"[오류] 복구 실행 중 예외 발생: {e}")
    else:
        print("[안내] deviceinstaller64.exe를 찾지 못해 Windows PnP 가상 디스플레이 자동 재활성화를 시도합니다...")
        ps_cmd = (
            "Get-PnpDevice -Class Display | "
            "Where-Object { $_.FriendlyName -match 'Virtual|Indirect|Idd|MttVDD|Parsec' } | "
            "ForEach-Object { Enable-PnpDevice -InstanceId $_.InstanceId -Confirm:$false -ErrorAction SilentlyContinue; "
            "Write-Output ('활성화 시도: ' + $_.FriendlyName + ' [' + $_.Status + ']') }"
        )
        res = subprocess.run(["powershell", "-NoProfile", "-Command", ps_cmd], capture_output=True, text=True)
        out = (res.stdout or "").strip()
        if out:
            print(out)
            print("\n✅ 가상 디스플레이 장치 활성화 요청을 완료했습니다.")
        else:
            print("⚠️ 이 PC에 설치된 가상 모니터 드라이버(VDD)가 발견되지 않았습니다.")
            print("   가상 모니터 드라이버(Virtual Display Driver)를 먼저 설치해 주세요.")

    check_monitors()


def main():
    if sys.platform == "win32":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass
        os.system("title VirtualMonitorTools - 정승찬(jscsarik)")

    if "--restore" in sys.argv:
        run_restore()
        input("\n창을 닫으려면 엔터(Enter) 키를 누르세요...")
        return

    while True:
        print("\n" + "=" * 60)
        print("  🖥️ VirtualMonitorTools - 가상 모니터 진단 & 원클릭 복구")
        print("  Developer : 정승찬 (jscsarik)")
        print("=" * 60)
        print("  [1] 🛠️ 가상 모니터 원클릭 복구 실행 (권장)")
        print("  [2] 🔍 현재 디스플레이 모니터 상태 진단")
        print("  [0] 🚪 종료")
        print("=" * 60)
        try:
            choice = input("원하시는 번호를 입력하세요 (1/2/0): ").strip()
        except EOFError:
            break

        if choice == "1":
            run_restore()
            input("\n메뉴로 돌아가려면 엔터를 누르세요...")
        elif choice == "2":
            check_monitors()
            input("\n메뉴로 돌아가려면 엔터를 누르세요...")
        elif choice == "0":
            break
        else:
            print("잘못 입력하셨습니다. 1, 2, 0 중에서 입력해 주세요.")


if __name__ == "__main__":
    main()
