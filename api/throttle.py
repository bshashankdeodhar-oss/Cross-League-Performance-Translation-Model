"""Bounded, single-process login throttling for the one-instance pilot."""
import time
from collections import deque
from threading import Lock
from fastapi import HTTPException


class LoginThrottle:
    def __init__(self, per_account=8, total=120, window=60, capacity=4096, clock=time.monotonic):
        self.per_account, self.total, self.window = per_account, total, window
        self.capacity, self.clock = capacity, clock
        self.accounts, self.requests, self.lock = {}, deque(), Lock()

    def check(self, username):
        now = self.clock()
        with self.lock:
            while self.requests and self.requests[0] <= now-self.window:
                self.requests.popleft()
            self.accounts = {key: times for key, times in self.accounts.items() if times and times[-1] > now-self.window}
            key = username[:100]  # Bound memory; arbitrary forwarded IP headers are never trusted.
            if len(self.requests) >= self.total or (key not in self.accounts and len(self.accounts) >= self.capacity):
                self.reject()
            self.requests.append(now)
            attempts = self.accounts.setdefault(key, deque())
            while attempts and attempts[0] <= now-self.window:
                attempts.popleft()
            if len(attempts) >= self.per_account:
                self.reject()
            attempts.append(now)

    @staticmethod
    def reject():
        raise HTTPException(status_code=429, detail='Too many sign-in attempts; try again later', headers={'Retry-After':'60'})


login_throttle = LoginThrottle()
