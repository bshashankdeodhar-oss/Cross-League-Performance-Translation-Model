"""Verify a deployed HTTPS pilot without printing credentials or tokens."""
import argparse
from getpass import getpass
import json
from urllib.parse import urlparse, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError


class SameOriginRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, newurl):
        old, new = urlparse(request.full_url), urlparse(newurl)
        if new.scheme != 'https' or new.netloc.casefold() != old.netloc.casefold():
            raise RuntimeError('Refusing cross-origin or non-HTTPS redirect before sending credentials')
        return super().redirect_request(request, response, code, message, headers, newurl)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--url', required=True)
    parser.add_argument('--username', required=True)
    args = parser.parse_args()
    base = args.url.rstrip('/')
    parsed = urlparse(base)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password:
        parser.error('Provide an HTTPS origin with no path or credentials')
    password = getpass('Account password: ')
    opener = build_opener(SameOriginRedirect())
    def request(path, data=None, token=None, form=False):
        headers = {}
        if token: headers['Authorization'] = 'Bearer '+token
        if data is not None:
            headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
            data = (urlencode(data) if form else json.dumps(data)).encode()
        try:
            # Default urllib HTTPS context validates the public certificate and hostname.
            with opener.open(Request(base+path,data=data,headers=headers),timeout=30) as response:
                if not response.url.startswith(base+'/'):
                    raise RuntimeError('Unexpected redirect origin')
                body=response.read()
                return response.status, json.loads(body) if 'json' in response.headers.get('Content-Type','') else body, response.headers
        except HTTPError as error:
            return error.code, None, error.headers
    def require(condition, message):
        if not condition: raise RuntimeError(message)
    require(request('/ready')[0] == 200,'Readiness failed')
    require(request('/api/predictions/history')[0] == 401,'Anonymous API access was allowed')
    status, auth, _ = request('/api/auth/login', {'username':args.username,'password':password}, form=True)
    require(status == 200,'Login failed')
    token=auth['access_token']
    status, profiles, _ = request('/api/players?search=Haaland',token=token)
    require(status == 200 and profiles and profiles[0]['minutes'] >= 600,'Player search failed')
    status, prediction, _ = request('/api/predict', {'player':profiles[0]['player'],'source_league':profiles[0]['league'],
        'target_league':'La Liga','target_team':'Real Madrid'}, token)
    require(status == 200 and prediction.get('model_release_id'),'Qualified prediction failed')
    require(prediction['source_season'] == profiles[0]['season'],'Inconsistent source season')
    status, history, _ = request('/api/predictions/history',token=token)
    require(status == 200 and any(row.get('forecast') == prediction for row in history),'Audit missing')
    status, _, headers = request('/')
    require(status == 200 and headers.get('Strict-Transport-Security'),'UI or HTTPS security headers missing')
    print('HTTPS certificate, readiness, named login, real forecast, audit history, and security headers passed.')
    print('Release:',prediction['model_release_id'])


if __name__ == '__main__':
    main()
