from pathlib import Path

from splitsnap import create_app

app = create_app({"DATABASE": str(Path(__file__).resolve().parent / "instance" / "portfolio-demo.sqlite")})

if __name__ == '__main__':
    app.run()
