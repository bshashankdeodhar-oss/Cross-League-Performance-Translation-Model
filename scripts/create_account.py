"""Create a named club account; passwords are prompted, never CLI arguments."""
import argparse
from getpass import getpass
from db.session import SessionLocal
from db.models import Club, User
from api.auth import hash_password


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--club', required=True)
    parser.add_argument('--username', required=True)
    parser.add_argument('--role', choices=['viewer', 'admin'], default='viewer')
    args = parser.parse_args()
    password = getpass('Password (12+ characters, at most 72 UTF-8 bytes): ')
    if len(password) < 12 or len(password.encode()) > 72 or password != getpass('Confirm password: '):
        parser.error('Password length or confirmation is invalid')
    with SessionLocal() as db:
        if db.query(User).filter_by(username=args.username).first():
            parser.error('Username already exists; refusing to overwrite membership')
        club = db.query(Club).filter_by(name=args.club).first()
        if club is None:
            club = Club(name=args.club)
            db.add(club)
            db.flush()
        db.add(User(username=args.username, role=args.role, club_id=club.club_id, hashed_password=hash_password(password)))
        db.commit()
    print('Account created')


if __name__ == '__main__':
    main()
