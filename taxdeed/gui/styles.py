from tkinter import ttk

# ---- paleta azul / blanco ----
AZUL = "#1565C0"
AZUL_OSC = "#0D47A1"
AZUL_CLARO = "#E8F1FC"
BLANCO = "#FFFFFF"
GRIS = "#F1F5FB"
BORDE = "#C8D8EE"
TXT = "#12233B"
TXT_SUAVE = "#5B6B80"
FILA_PAR = "#FFFFFF"
FILA_IMPAR = "#F4F8FD"


def aplicar(root):
    """Configura el tema ttk y devuelve el Style."""
    root.configure(bg=BLANCO)
    st = ttk.Style()
    st.theme_use("clam")

    st.configure(".", background=BLANCO, foreground=TXT, font=("Segoe UI", 10))
    st.configure("TFrame", background=BLANCO)
    st.configure("TLabel", background=BLANCO, foreground=TXT)
    st.configure("TCheckbutton", background=GRIS)
    st.configure("Blanco.TCheckbutton", background=BLANCO)
    st.configure("Header.TCheckbutton", background=AZUL, foreground=BLANCO)
    st.configure("TNotebook", background=BLANCO, borderwidth=0)
    st.configure("TNotebook.Tab", padding=(16, 7), font=("Segoe UI", 10, "bold"))
    st.map("TNotebook.Tab", background=[("selected", AZUL), ("!selected", AZUL_CLARO)],
           foreground=[("selected", BLANCO), ("!selected", AZUL_OSC)])
    st.configure("TEntry", fieldbackground=BLANCO, bordercolor=BORDE)

    st.configure("Azul.TButton", background=AZUL, foreground=BLANCO,
                 borderwidth=0, padding=(10, 9), font=("Segoe UI", 10, "bold"))
    st.map("Azul.TButton",
           background=[("active", AZUL_OSC), ("disabled", "#9DB8DD")])

    st.configure("Sec.TButton", background=AZUL_CLARO, foreground=AZUL_OSC,
                 borderwidth=0, padding=(8, 7), font=("Segoe UI", 10))
    st.map("Sec.TButton",
           background=[("active", "#D3E4F8"), ("disabled", GRIS)])

    st.configure("TLabelframe", background=GRIS, bordercolor=BORDE)
    st.configure("TLabelframe.Label", background=GRIS, foreground=AZUL_OSC,
                 font=("Segoe UI", 10, "bold"))

    st.configure("Treeview", rowheight=26, fieldbackground=BLANCO,
                 background=BLANCO, borderwidth=0, font=("Segoe UI", 9))
    st.configure("Treeview.Heading", background=AZUL, foreground=BLANCO,
                 relief="flat", padding=(6, 6), font=("Segoe UI", 9, "bold"))
    st.map("Treeview.Heading", background=[("active", AZUL_OSC)])
    st.map("Treeview", background=[("selected", AZUL)],
           foreground=[("selected", BLANCO)])

    st.configure("Blue.Horizontal.TProgressbar", background=AZUL, troughcolor=GRIS,
                 borderwidth=0)
    return st
