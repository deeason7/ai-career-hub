"""Auth page — login and register tabs."""

import requests
import streamlit as st

from careerhub_frontend import showcase
from careerhub_frontend.api_client import API_URL, detail, safe_json
from careerhub_frontend.components import show_error, show_success
from careerhub_frontend.session import cookie_set, start_session
from careerhub_frontend.views.demo import ACTIVE_KEY


def page_auth(cookie_manager) -> None:
    st.title("🚀 AI Career Hub")
    demo, account = st.columns([2, 3])
    with demo:
        st.subheader("Try the app")
        st.write("Explore the workspace with sample data. No account needed.")
        if st.button("Request demo", type="primary"):
            st.session_state[ACTIVE_KEY] = True
            st.rerun()
    with account:
        st.subheader("Sign in")
        _account_forms(cookie_manager)
    showcase.render()


def _account_forms(cookie_manager) -> None:
    tab_login, tab_register = st.tabs(["🔐 Login", "📝 Register"])

    with tab_login:
        with st.form("login_form"):
            email = st.text_input("Email")
            password = st.text_input("Password", type="password")
            if st.form_submit_button("Login", type="primary"):
                resp = None
                try:
                    with st.spinner("Signing in…"):
                        resp = requests.post(
                            f"{API_URL}/auth/login",
                            data={"username": email, "password": password},
                            timeout=30,
                        )
                except requests.exceptions.RequestException:
                    st.warning(
                        "⏳ **Couldn't reach the server** — it may be waking from a "
                        "cold start (~90s). Please wait a moment and try again."
                    )

                if resp is not None:
                    if resp.status_code == 200:
                        data = safe_json(resp, {})
                        token = data.get("access_token") if isinstance(data, dict) else None
                        if not isinstance(token, str) or not token:
                            show_error("Login failed: no token received.")
                            return
                        # Keep the refresh token in server-side session only
                        # (never a browser cookie) so api() can refresh on 401.
                        start_session(st.session_state, token, resp.cookies.get("refresh_token"))
                        cookie_set(cookie_manager, "auth_token", token)
                        # The shared restore path loads /me and lets the user retry
                        # a temporary outage without submitting their password again.
                        show_success("Logged in!")
                        st.rerun()
                    elif resp.status_code == 503:
                        st.warning(
                            "⏳ **Database is still warming up** — this is normal after a cold start.\n\n"
                            "Please wait **~30 seconds** and try again."
                        )
                    elif resp.status_code == 429:
                        show_error("Too many login attempts. Please wait 1 minute and try again.")
                    else:
                        show_error(detail(resp, "Login failed."))

    with tab_register:
        with st.form("register_form"):
            name = st.text_input("Full Name")
            r_email = st.text_input("Email")
            r_password = st.text_input("Password", type="password")
            st.caption(
                "🔒 Min 12 characters · at least 1 digit · at least 1 uppercase letter or symbol"
            )
            if st.form_submit_button("Create Account", type="primary"):
                resp = None
                try:
                    with st.spinner("Creating your account…"):
                        resp = requests.post(
                            f"{API_URL}/auth/register",
                            json={"email": r_email, "full_name": name, "password": r_password},
                            timeout=30,
                        )
                except requests.exceptions.RequestException:
                    st.warning(
                        "⏳ **Couldn't reach the server** — it may be waking from a "
                        "cold start (~90s). Please wait a moment and try again."
                    )

                if resp is not None:
                    if resp.status_code == 201:
                        show_success("Account created! Please log in.")
                    elif resp.status_code == 503:
                        st.warning(
                            "⏳ **Database is still warming up** — this is normal after a cold start.\n\n"
                            "Please wait **~30 seconds** and try again."
                        )
                    elif resp.status_code == 429:
                        show_error(
                            "Too many registration attempts. Please wait 1 minute and try again."
                        )
                    else:
                        show_error(detail(resp, "Registration failed."))
