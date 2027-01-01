import sys


def main():
    args = sys.argv[1:]
    if "--safe" in args:              # start with nothing running in the background (for troubleshooting)
        import os
        os.environ["ARMSTRONG_SAFE"] = "1"
        args = [a for a in args if a != "--safe"]
    if "--launched" in args:            # started from ARMSTRONG's own shortcut: allowed to place its window
        import os
        os.environ["ARMSTRONG_LAUNCHED"] = "1"
        args = [a for a in args if a != "--launched"]
    if args[:1] == ["setup"]:
        from armstrong.installer import run
        return run()
    if args[:1] == ["update"]:
        from armstrong.services import updater
        print(updater.cli_update())
        return 0
    if args[:1] in (["--version"], ["-V"]):
        from armstrong import VERSION
        print("ARMSTRONG", VERSION)
        return 0
    from armstrong.ui.app import run
    return run(skip_splash="--no-splash" in args)


if __name__ == "__main__":
    sys.exit(main() or 0)
