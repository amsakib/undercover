"""Empty the database and seed it again from data/: `npm run seed`."""

from backend.db import reseed

if __name__ == "__main__":
    reseed()
