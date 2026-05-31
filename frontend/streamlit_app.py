"""Optional Streamlit frontend scaffold.

Install Streamlit separately if you want to run this UI:
```
pip install streamlit
streamlit run frontend/streamlit_app.py
```
"""


def main() -> None:
    try:
        import streamlit as st
    except ImportError:
        raise SystemExit("Streamlit is not installed. Run: pip install streamlit")

    st.title("Remindly")
    st.write("Streamlit scaffold for the MemoryOS-style layout.")
    st.info("The FastAPI/browser UI remains the primary frontend for now.")


if __name__ == "__main__":
    main()

