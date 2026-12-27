import os

API_KEY = os.environ["API_KEY"]
DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///demo.db")


def main():
    print("demo app configured:", bool(API_KEY), DATABASE_URL.split(":")[0])


if __name__ == "__main__":
    main()
