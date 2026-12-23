"""Which localhost mentions in a deployed script count as an endpoint. The code samples are what builds and libraries really ship."""
from __future__ import annotations

import pytest

from localhostage.bundle_refs import ENDPOINT, MENTION, UNCLEAR, find_local_refs


def uses(text: str) -> list[str]:
    return [r.use for r in find_local_refs(text, "app.js")]


@pytest.mark.parametrize("code", [
    'const API = "http://localhost:3000/api"; fetch(API + "/answer");',
    'const s="https://cdn.example.com",a="http://localhost:8000";fetch(`${a}/x`)',
    'var at=`http://127.0.0.1:8002`;const call=(e,t)=>fetch(`${at}${e}`,t)',
    'var a="http://localhost:8000";fetch("".concat(a,"/x"))',
    'const a="http://localhost:8000",c=axios.create({baseURL:a})',
    'window.API_URL="http://localhost:3000";fetch(window.API_URL+"/x")',
    '$.ajax({type:"GET",url:"http://localhost:3000/api"})',
    'new ApolloClient({uri:"http://localhost:4000/graphql"})',
    'axios.create({baseURL:"http://localhost:8000"})',
    'axios.create({timeout:5,baseURL:"http://localhost"})',
    'fetch("http://localhost:3000/api/x")',
    "fetch('http://127.0.0.1:8000/x')",
    "fetch(`http://localhost:3000/items/${id}`)",
    'fetch("http://localhost:3000"+e)',
    'x.open("GET","http://localhost:3000/data")',
    'new WebSocket("ws://localhost:8000/ws")',
    'const u="http://localhost:"+port;fetch(u+"/api")',
    '{\n  // the api\n  "apiUrl": "http://localhost:3000"\n}',
    'window.__CFG__=JSON.parse(\'{"api":"http://localhost:3000"}\')',
    'push([1,"{\\"apiUrl\\":\\"http://localhost:3000\\"}"])',
    # the value of the variable was missing when these were built
    'const u={BASE_URL:"/",MODE:"production"}.VITE_API_URL||"http://localhost:8000"',
    'const u=void 0??"http://localhost:8000"',
    'const u=n.env.NEXT_PUBLIC_API_URL||"http://localhost:8000"',
])
def test_a_configured_or_requested_loopback_url_is_an_endpoint(code: str) -> None:
    assert uses(code) == [ENDPOINT]


@pytest.mark.parametrize("code", [
    'ValidationURL(s){return!(!s||s.indexOf("localhost")>=0||s.indexOf("127.0.0.1")>=0||"none"===s)}',
    'const local=location.hostname==="localhost"||"127.0.0.1"===location.hostname',
    'switch(h){case"localhost":case "127.0.0.1":return!0}',
    'if(url.startsWith("http://localhost:3000")){}',
    'if("http://localhost:3000"===location.origin){}',
    '["http://localhost:3000","http://127.0.0.1:3000"].includes(location.origin)',
    '/^(localhost|127)/.test(h)',
    'throw Error("Could not reach http://localhost:3000, is it running?")',
    'throw Error("http://localhost:3000 did not answer")',
    '// run it on "http://localhost:3000" first',
    'x();/* "http://localhost:3000" */',
    'e.jsx("input",{placeholder:"http://localhost:11434"})',
    # a base to parse paths with, not an address anybody calls
    'const o=b&&window.location.href||"http://localhost";',
    'let r="http://localhost";"undefined"!=typeof window&&(r=window.location.origin)',
    'new URL(e,"http://localhost")',
    'const HOST="localhost"',
])
def test_a_word_a_guard_or_a_placeholder_is_only_a_mention(code: str) -> None:
    assert set(uses(code)) == {MENTION}


@pytest.mark.parametrize("code", [
    'const u=cfg.apiUrl||"http://localhost:8000"',
    'const u={VITE_API_URL:"https://api.example.com"}.VITE_API_URL||"http://localhost:8000"',
    'const u=isProd?"https://api.example.com":"http://localhost:3000"',
    'const u=prod\n  ? url\n  : "http://localhost:3000"',
    'r("http://localhost:3000")',
    # stored, but nothing in the script shows a request being made with it
    'const s="http://localhost:8000";export{s as a}',
    'let Bi={url:`http://localhost:9999`,storageKey:`supabase.auth.token`}',
    'const X="http://localhost:9999",Y={url:X,storageKey:"supabase.auth.token"}',
    '{"servers":[{"url":"http://localhost:8000"}]}',
    'const u="http://"+"localhost:3000"',
    'e.jsx("a",{href:"http://localhost:3000/admin"})',
])
def test_a_loopback_url_whose_use_the_code_does_not_show_is_unclear(code: str) -> None:
    assert uses(code) == [UNCLEAR]


@pytest.mark.parametrize("code", [
    'location.hostname==="localhost"&&(api="http://localhost:3000")',
    'if(location.hostname==="localhost"){api="http://localhost:3000"}',
    'const api=location.hostname.includes("localhost")?{url:"http://localhost:3000"}:{url:"/api"}',
])
def test_an_endpoint_behind_a_localhost_test_is_unclear(code: str) -> None:
    assert uses(code) == [MENTION, UNCLEAR]


def test_accept_headers_and_globs_are_not_read_as_comments() -> None:
    assert uses('axios.create({headers:{Accept:"*/*",Type:"image/*"},baseURL:"http://localhost:8000"})') == [ENDPOINT]


def test_a_guard_and_an_endpoint_in_one_file_are_told_apart() -> None:
    refs = find_local_refs('const ok=s=>s.indexOf("localhost")<0;const API="http://localhost:3000/api";fetch(API+"/x")', "vendor.js")
    assert [r.use for r in refs] == [MENTION, ENDPOINT]
    assert "http://localhost:3000/api" in refs[1].snippet
