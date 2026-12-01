import streamlit as st
import pandas as pd
import datetime
import hashlib
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import io

# Librerie per il PDF con gestione testo
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib import colors
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, Image, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle

# Nuova libreria per Supabase
from st_supabase_connection import SupabaseConnection

# --- CONFIGURAZIONE PAGINA ---
st.set_page_config(page_title="Gestionale Cantieri", page_icon="🏗️", layout="wide")

# --- CONNESSIONE DATABASE (SUPABASE) ---
conn = st.connection("supabase", type=SupabaseConnection)
supabase = conn.client

# --- FUNZIONE PER FORMATO DATA ITALIANO ---
def formatta_data_italiana(data_str):
    if not data_str:
        return ""
    try:
        data_obj = datetime.datetime.strptime(str(data_str)[:10], "%Y-%m-%d")
        return data_obj.strftime("%d/%m/%Y")
    except:
        return str(data_str)

# --- FUNZIONE PULSANTE TORNA ALLA HOME ---
def torna_alla_home():
    if st.button("⬅️ Torna alla Home", key=f"home_btn_{st.session_state.get('current_page', '')}"):
        st.session_state.current_page = "Home"
        st.rerun()
    st.divider()

# --- AUTENTICAZIONE ---
def verify_login(username, password):
    try:
        response = supabase.table("users").select("password_hash, is_admin").eq("username", username).execute()
        if response.data:
            user = response.data[0]
            hashed_pw = hashlib.sha256(password.encode()).hexdigest()
            if user['password_hash'] == hashed_pw:
                return (username, user['is_admin'])
        return None
    except Exception as e:
        st.error(f"Errore di connessione: {e}")
        return None

if 'logged_in' not in st.session_state:
    st.session_state.logged_in = False
if 'current_page' not in st.session_state:
    st.session_state.current_page = "Home"
if 'is_admin' not in st.session_state:
    st.session_state.is_admin = False

def login_page():
    st.markdown("<h1 style='text-align: center; color: #2C3E50;'>🏗️ Gestionale Cantieri</h1>", unsafe_allow_html=True)
    col1, col2, col3 = st.columns([1, 2, 1])
    with col2:
        with st.form("login_form"):
            username = st.text_input("Username")
            password = st.text_input("Password", type="password")
            submit = st.form_submit_button("Accedi", use_container_width=True)
            if submit:
                user = verify_login(username, password)
                if user:
                    st.session_state.logged_in = True
                    st.session_state.username = user[0]
                    st.session_state.is_admin = user[1]
                    st.rerun()
                else:
                    st.error("Credenziali non valide.")

# --- FUNZIONI DI SUPPORTO ---
def get_cantieri():
    response = supabase.table("preventivi").select("id, indirizzo").execute()
    return pd.DataFrame(response.data)

def get_operai():
    response = supabase.table("operai").select("*").execute()
    return pd.DataFrame(response.data)

def get_fornitori():
    response = supabase.table("fornitori").select("*").execute()
    return pd.DataFrame(response.data)

def calcola_quote_amministrative(data_inizio, data_fine, includi_esterne=True):
    res_amm = supabase.table("costo_amministrativo").select("importo").gte("data", str(data_inizio)).lte("data", str(data_fine)).execute()
    tot_amm = sum(float(item['importo'] or 0) for item in res_amm.data)
    
    res_man = supabase.table("costo_manodopera").select("cantiere_id, ore, operaio").gte("data", str(data_inizio)).lte("data", str(data_fine)).execute()
    df_ore = pd.DataFrame(res_man.data)
    
    if df_ore.empty:
        return {'quote': {}, 'tot_amm': tot_amm, 'tot_amm_ripartito': 0, 'tot_ore': 0, 'ore_per_cantiere': {}}

    if not includi_esterne:
        res_operai = supabase.table("operai").select("nome").eq("tipo", "Interno").execute()
        operai_interni = [o['nome'] for o in res_operai.data]
        df_ore = df_ore[df_ore['operaio'].isin(operai_interni)]
    
    if df_ore.empty:
         return {'quote': {}, 'tot_amm': tot_amm, 'tot_amm_ripartito': 0, 'tot_ore': 0, 'ore_per_cantiere': {}}

    df_ore['ore'] = pd.to_numeric(df_ore['ore'], errors='coerce').fillna(0)
    ore_grouped = df_ore.groupby('cantiere_id')['ore'].sum().to_dict()
    ore_per_cantiere = {int(k): float(v) for k, v in ore_grouped.items()}
    tot_ore = sum(ore_per_cantiere.values())
    
    quote = {}
    if tot_ore > 0 and tot_amm > 0:
        somma_quote = 0.0
        lista_items = list(ore_per_cantiere.items())
        for i, (cid, ore) in enumerate(lista_items):
            if i < len(lista_items) - 1:
                quota = round(tot_amm * (ore / tot_ore), 2)
                quote[cid] = quota
                somma_quote += quota
            else:
                quote[cid] = round(tot_amm - somma_quote, 2)
                
    return {
        'quote': quote,
        'tot_amm': tot_amm,
        'tot_amm_ripartito': sum(quote.values()),
        'tot_ore': tot_ore,
        'ore_per_cantiere': ore_per_cantiere
    }

# --- PAGINE ---
def page_home():
    st.title("🏠 Home")
    st.write("GESTIONE CANTIERE. Situazione attualizzata.")
    try:
        res_cant = supabase.table("preventivi").select("id", count="exact").eq("stato", "Attivo").execute()
        num_cantieri = res_cant.count if res_cant.count else 0
        
        res_inc = supabase.table("incassi").select("imponibile, cantiere_id").execute()
        res_man = supabase.table("costo_manodopera").select("totale, cantiere_id").execute()
        res_mat = supabase.table("costo_materiali").select("imponibile, cantiere_id").execute()
        res_amm = supabase.table("costo_amministrativo").select("importo").execute()
        res_prev = supabase.table("preventivi").select("id").eq("stato", "Attivo").execute()
        
        attivi = [p['id'] for p in res_prev.data]
        
        tot_incassi = sum(float(i['imponibile'] or 0) for i in res_inc.data if i['cantiere_id'] in attivi)
        tot_costi_pers = sum(float(c['totale'] or 0) for c in res_man.data if c['cantiere_id'] in attivi)
        tot_costi_mat = sum(float(c['imponibile'] or 0) for c in res_mat.data if c['cantiere_id'] in attivi)
        tot_costi_amm = sum(float(c['importo'] or 0) for c in res_amm.data)
        
        tot_costi = tot_costi_pers + tot_costi_mat + tot_costi_amm
        saldo = tot_incassi - tot_costi
        
        col1, col2, col3, col4 = st.columns(4)
        col1.metric(label="🏗️ Cantieri Attivi", value=num_cantieri)
        col2.metric(label="💰 Incassi (Imponibile)", value=f"€ {tot_incassi:,.2f}")
        col3.metric(label="📉 Costi Totali", value=f"€ {tot_costi:,.2f}", delta_color="inverse")
        col4.metric(label="⚖️ Saldo", value=f"€ {saldo:,.2f}", delta_color="normal" if saldo >= 0 else "inverse")
    except Exception as e:
        st.error(f"Errore caricamento dati: {e}")

    st.divider()
    st.subheader("🚀 Accessi Rapidi")
    
    # Riga 1: Anagrafiche, Costi, Incassi
    col_btn1, col_btn2, col_btn3 = st.columns(3)
    with col_btn1:
        if st.button("👥 Anagrafiche", use_container_width=True, key="home_btn_anagrafiche"): st.session_state.current_page = "Anagrafiche"; st.rerun()
    with col_btn2:
        if st.button("📉 Inserisci Costi", use_container_width=True, key="home_btn_costi"): st.session_state.current_page = "Costi"; st.rerun()
    with col_btn3:
        if st.button("💰 Incassi", use_container_width=True, key="home_btn_incassi"): st.session_state.current_page = "Incassi"; st.rerun()

    # Riga 2: Pagamenti, Avanzamento, Riepilogo
    col_btn4, col_btn5, col_btn6 = st.columns(3)
    with col_btn4:
        if st.button("💸 Pagamenti", use_container_width=True, key="home_btn_pagamenti"): st.session_state.current_page = "Pagamenti"; st.rerun()
    with col_btn5:
        if st.button("📈 Avanzamento Cantieri", use_container_width=True, key="home_btn_avanzamento"): st.session_state.current_page = "Avanzamento"; st.rerun()
    with col_btn6:
        if st.button("📊 Riepilogo", use_container_width=True, key="home_btn_riepilogo"): st.session_state.current_page = "Riepilogo"; st.rerun()

    # Riga 3: Bilanci e Stampe
    col_btn7, col_btn8 = st.columns(2)
    with col_btn7:
        if st.button("⚖️ Bilanci", use_container_width=True, key="home_btn_bilanci"): st.session_state.current_page = "Bilanci"; st.rerun()
    with col_btn8:
        if st.button("🖨️ Stampe", use_container_width=True, key="home_btn_stampe"): st.session_state.current_page = "Stampe"; st.rerun()

def page_anagrafiche():
    torna_alla_home()
    st.title("👥 Anagrafiche Generali")
    
    tab_cantieri, tab_operai, tab_fornitori, tab_categorie = st.tabs(["🏗️ Cantieri", "👷 Operai", "🏢 Fornitori", "📑 Categorie Amministrative"])
    
    # --- TAB CANTIERI ---
    with tab_cantieri:
        st.subheader("📋 Gestione Cantieri")
        with st.expander("➕ Aggiungi Nuovo Cantiere"):
            with st.form("nuovo_cantiere_form", clear_on_submit=True):
                col1, col2, col3 = st.columns(3)
                data = col1.date_input("Data", datetime.date.today(), format="DD/MM/YYYY")
                n_prev = col2.text_input("N. Preventivo")
                cliente = col3.text_input("Cliente")
                col4, col5, col6 = st.columns(3)
                indirizzo = col4.text_input("Indirizzo Cantiere")
                piva = col5.text_input("P.IVA")
                descrizione = col6.text_input("Descrizione")
                col7, col8 = st.columns(2)
                importo_prev = col7.number_input("Importo Prev. (€)", min_value=0.0, step=100.0)
                importo_contratto = col8.number_input("Importo Contratto (€)", min_value=0.0, step=100.0)
                
                if st.form_submit_button("Salva Cantiere"):
                    if cliente and indirizzo:
                        data_dict = {"data": str(data), "n_prev": n_prev, "cliente": cliente, "indirizzo": indirizzo, "piva": piva, "descrizione": descrizione, "importo_prev": importo_prev, "importo_contratto": importo_contratto, "stato": "Attivo"}
                        supabase.table("preventivi").insert(data_dict).execute()
                        st.success("Cantiere inserito!"); st.rerun()
                    else:
                        st.error("Cliente e Indirizzo sono obbligatori.")

        st.divider()
        try:
            res = supabase.table("preventivi").select("*").execute()
            df = pd.DataFrame(res.data)
        except Exception as e:
            st.error(f"Errore: {e}")
            df = pd.DataFrame()
        
        if not df.empty:
            df_display = df.copy()
            if 'data' in df_display.columns:
                df_display['data'] = df_display['data'].apply(formatta_data_italiana)
            st.dataframe(df_display, use_container_width=True)
            
            st.subheader("Gestisci Cantiere Selezionato")
            cantiere_sel = st.selectbox("Seleziona Cantiere:", df['id'].tolist(), format_func=lambda x: f"ID {x} - {df[df['id']==x]['indirizzo'].values[0]}", key="sel_cantiere")
            cantiere_data = df[df['id'] == cantiere_sel].iloc[0]
            
            col_az1, col_az2 = st.columns(2)
            if cantiere_data.get('stato', 'Attivo') == 'Attivo':
                if col_az1.button("🔴 Chiudi Cantiere", use_container_width=True, key="btn_chiudi_cant"):
                    supabase.table("preventivi").update({"stato": "Chiuso"}).eq("id", cantiere_sel).execute(); st.rerun()
            else:
                if col_az1.button("🟢 Riapri Cantiere", use_container_width=True, key="btn_riapri_cant"):
                    supabase.table("preventivi").update({"stato": "Attivo"}).eq("id", cantiere_sel).execute(); st.rerun()
            
            with col_az2:
                if st.button("🗑️ Elimina Cantiere", type="primary", use_container_width=True, key="btn_elimina_cant"):
                    st.session_state.confirm_delete_cantiere = True
            
            if st.session_state.get('confirm_delete_cantiere'):
                st.warning("Sei sicuro? Questa azione è irreversibile.")
                if st.button("Sì, elimina definitivamente", key="btn_conferma_elimina_cant"):
                    supabase.table("preventivi").delete().eq("id", cantiere_sel).execute()
                    st.session_state.confirm_delete_cantiere = False
                    st.success("Cantiere eliminato."); st.rerun()

            with st.expander("✏️ Modifica Dati Cantiere"):
                with st.form("modifica_cantiere_form"):
                    m_cliente = st.text_input("Cliente", value=cantiere_data['cliente'])
                    m_indirizzo = st.text_input("Indirizzo", value=cantiere_data['indirizzo'])
                    m_descrizione = st.text_input("Descrizione", value=cantiere_data['descrizione'])
                    m_importo_prev = st.number_input("Importo Preventivo (€)", value=float(cantiere_data['importo_prev']))
                    m_importo = st.number_input("Importo Contratto (€)", value=float(cantiere_data['importo_contratto']))
                    
                    if st.form_submit_button("Salva Modifiche"):
                        update_dict = {"cliente": m_cliente, "indirizzo": m_indirizzo, "descrizione": m_descrizione, "importo_prev": m_importo_prev, "importo_contratto": m_importo}
                        supabase.table("preventivi").update(update_dict).eq("id", cantiere_sel).execute()
                        st.success("Modifiche salvate!"); st.rerun()
        else:
            st.info("Nessun cantiere presente.")

    # --- TAB OPERAI ---
    with tab_operai:
        filtro_tipo_operaio = st.radio("Filtra per tipo:", ["Tutti", "Interno", "Esterno"], horizontal=True, key="filtro_tipo_operaio")
        with st.expander("➕ Nuovo Operaio"):
            with st.form("nuovo_operaio", clear_on_submit=True):
                nome = st.text_input("Nome Operaio")
                ruolo = st.text_input("Ruolo")
                tipo = st.selectbox("Tipo", ["Interno", "Esterno"])
                costo = st.number_input("Costo Orario (€)", min_value=0.0, step=1.0)
                if st.form_submit_button("Salva Operaio"):
                    if nome:
                        supabase.table("operai").insert({"nome": nome, "ruolo": ruolo, "costo_orario": costo, "tipo": tipo}).execute()
                        st.success("Operaio aggiunto!"); st.rerun()
        
        try:
            res = supabase.table("operai").select("*").execute()
            df_op = pd.DataFrame(res.data)
            if not df_op.empty and filtro_tipo_operaio != "Tutti":
                df_op = df_op[df_op['tipo'] == filtro_tipo_operaio]
        except: df_op = pd.DataFrame()
            
        if not df_op.empty:
            st.dataframe(df_op.rename(columns={'id': 'ID', 'nome': 'Nome', 'ruolo': 'Ruolo', 'costo_orario': 'Costo Orario', 'tipo': 'Tipo'}), use_container_width=True)
            st.subheader("Gestisci Operaio")
            op_sel = st.selectbox("Seleziona Operaio", df_op['nome'].tolist(), key="sel_operaio")
            op_data = df_op[df_op['nome'] == op_sel].iloc[0]
            col1, col2 = st.columns(2)
            with col1:
                with st.form("modifica_operaio"):
                    new_nome = st.text_input("Nome", value=op_data['nome'])
                    new_ruolo = st.text_input("Ruolo", value=op_data['ruolo'])
                    new_tipo = st.selectbox("Tipo", ["Interno", "Esterno"], index=0 if op_data['tipo'] == "Interno" else 1)
                    new_costo = st.number_input("Costo Orario (€)", value=float(op_data['costo_orario']))
                    if st.form_submit_button("Salva Modifiche"):
                        supabase.table("operai").update({"nome": new_nome, "ruolo": new_ruolo, "costo_orario": new_costo, "tipo": new_tipo}).eq("nome", op_sel).execute()
                        st.success("Modifiche salvate!"); st.rerun()
            with col2:
                if st.button("Elimina Operaio", type="primary", key="btn_elimina_operaio"):
                    supabase.table("operai").delete().eq("nome", op_sel).execute()
                    st.success("Operaio eliminato!"); st.rerun()
        else:
            st.info("Nessun operaio trovato.")

    # --- TAB FORNITORI ---
    with tab_fornitori:
        with st.expander("➕ Nuovo Fornitore"):
            with st.form("nuovo_fornitore", clear_on_submit=True):
                nome_f = st.text_input("Nome Fornitore")
                piva_f = st.text_input("P.IVA")
                contatto = st.text_input("Contatto")
                if st.form_submit_button("Salva Fornitore"):
                    if nome_f:
                        supabase.table("fornitori").insert({"nome": nome_f, "piva": piva_f, "contatto": contatto}).execute()
                        st.success("Fornitore aggiunto!"); st.rerun()
        
        try:
            res = supabase.table("fornitori").select("*").execute()
            df_forn = pd.DataFrame(res.data)
        except: df_forn = pd.DataFrame()
            
        st.dataframe(df_forn, use_container_width=True)
        if not df_forn.empty:
            st.subheader("Gestisci Fornitore")
            forn_sel = st.selectbox("Seleziona Fornitore", df_forn['nome'].tolist(), key="sel_fornitore")
            forn_data = df_forn[df_forn['nome'] == forn_sel].iloc[0]
            col1, col2 = st.columns(2)
            with col1:
                with st.form("modifica_fornitore"):
                    new_piva = st.text_input("P.IVA", value=forn_data['piva'])
                    new_contatto = st.text_input("Contatto", value=forn_data['contatto'])
                    if st.form_submit_button("Salva Modifiche"):
                        supabase.table("fornitori").update({"piva": new_piva, "contatto": new_contatto}).eq("nome", forn_sel).execute()
                        st.success("Modifiche salvate!"); st.rerun()
            with col2:
                if st.button("Elimina Fornitore", type="primary", key="btn_elimina_fornitore"):
                    supabase.table("fornitori").delete().eq("nome", forn_sel).execute()
                    st.success("Fornitore eliminato!"); st.rerun()

    # --- TAB CATEGORIE AMMINISTRATIVE ---
    with tab_categorie:
        with st.expander("➕ Nuova Categoria di Spesa"):
            with st.form("nuova_categoria", clear_on_submit=True):
                nome_cat = st.text_input("Nome Categoria (es. Commercialista, Elettricità)")
                if st.form_submit_button("Salva Categoria"):
                    if nome_cat:
                        try:
                            supabase.table("categorie_amministrative").insert({"nome": nome_cat}).execute()
                            st.success("Categoria aggiunta!")
                        except: st.error("Questa categoria esiste già.")
                        st.rerun()
        
        try:
            res = supabase.table("categorie_amministrative").select("*").execute()
            df_cat = pd.DataFrame(res.data)
        except: df_cat = pd.DataFrame()
            
        st.dataframe(df_cat, use_container_width=True)
        if not df_cat.empty:
            st.subheader("Gestisci Categoria")
            cat_sel = st.selectbox("Seleziona Categoria", df_cat['nome'].tolist(), key="sel_categoria")
            col1, col2 = st.columns(2)
            with col1:
                with st.form("modifica_categoria"):
                    new_nome = st.text_input("Nuovo Nome", value=cat_sel)
                    if st.form_submit_button("Rinomina"):
                        supabase.table("categorie_amministrative").update({"nome": new_nome}).eq("nome", cat_sel).execute()
                        st.success("Categoria rinominata!"); st.rerun()
            with col2:
                if st.button("Elimina Categoria", type="primary", key="btn_elimina_categoria"):
                    supabase.table("categorie_amministrative").delete().eq("nome", cat_sel).execute()
                    st.success("Categoria eliminata!"); st.rerun()

def page_pagamenti():
    torna_alla_home()
    st.title("💸 Gestione Pagamenti")
    st.write("Registra i pagamenti effettuati per tenere traccia della liquidità (distinta dai costi).")
    
    try:
        df_cantieri = get_cantieri()
        df_operai = get_operai()
        df_fornitori = get_fornitori()
        res_cat = supabase.table("categorie_amministrative").select("nome").execute()
        lista_categorie = [c['nome'] for c in res_cat.data]
    except:
        st.error("Errore nel caricamento delle anagrafiche.")
        return

    opzioni_cantieri = [("Nessuno", 0)] + [(row['indirizzo'], row['id']) for _, row in df_cantieri.iterrows()]

    tab1, tab2, tab3 = st.tabs(["👷 Pagamenti Operai", "🏢 Pagamenti Fornitori", "📑 Pagamenti Amministrativi"])

    # --- TAB 1: PAGAMENTI OPERAI (CON RIPARTIZIONE AUTOMATICA) ---
    with tab1:
        st.subheader("Registra Pagamento a Operaio (Ripartizione Automatica)")
        
        col_sel1, col_sel2 = st.columns(2)
        operaio_sel = col_sel1.selectbox("Seleziona Operaio", df_operai['nome'].tolist() if not df_operai.empty else [], key="p_op_sel_pre")
        
        # Mostriamo l'anteprima della ripartizione solo se è selezionato un operaio
        if operaio_sel:
            # 1. Calcoliamo i costi maturati dall'operaio per ogni cantiere
            res_costi_op = supabase.table("costo_manodopera").select("cantiere_id, totale").eq("operaio", operaio_sel).execute()
            df_costi_op = pd.DataFrame(res_costi_op.data)
            
            if not df_costi_op.empty:
                # Sommiamo i totali per cantiere
                df_raggruppato = df_costi_op.groupby('cantiere_id')['totale'].sum().reset_index()
                df_raggruppato['CantiereNome'] = df_raggruppato['cantiere_id'].apply(lambda x: dict(opzioni_cantieri).get(x, x))
                tot_maturato = df_raggruppato['totale'].sum()
                
                # 2. Calcoliamo il già pagato (globale, per sapere il saldo totale)
                res_pag_op = supabase.table("pagamenti").select("importo").eq("tipo", "Operaio").eq("riferimento", operaio_sel).execute()
                tot_pagato = sum(float(r['importo']) for r in res_pag_op.data) if res_pag_op.data else 0.0
                saldo_totale = tot_maturato - tot_pagato
                
                st.info(f"**Situazione complessiva di {operaio_sel}:** Maturato: **€ {tot_maturato:,.2f}** | Già pagato: **€ {tot_pagato:,.2f}** | **Saldo Totale da pagare: € {saldo_totale:,.2f}**")
                
                if tot_maturato > 0:
                    # Calcoliamo le percentuali
                    df_raggruppato['Percentuale'] = (df_raggruppato['totale'] / tot_maturato) * 100
                    
                    st.write("Le quote di ripartizione del pagamento saranno basate su questi valori:")
                    df_mostra = df_raggruppato[['CantiereNome', 'totale', 'Percentuale']].copy()
                    df_mostra['totale'] = df_mostra['totale'].apply(lambda x: f"€ {x:,.2f}")
                    df_mostra['Percentuale'] = df_mostra['Percentuale'].apply(lambda x: f"{x:.1f}%")
                    st.dataframe(df_mostra.rename(columns={'CantiereNome': 'Cantiere', 'totale': 'Costo Maturato', 'Percentuale': 'Quota %'}), use_container_width=True)
            else:
                st.warning("Questo operaio non ha costi registrati in nessun cantiere.")
                df_raggruppato = pd.DataFrame()
                tot_maturato = 0

        with st.form("form_pag_operaio", clear_on_submit=True):
            col1, col2 = st.columns(2)
            data_p = col1.date_input("Data Pagamento", datetime.date.today(), format="DD/MM/YYYY", key="p_data_op")
            st.write(f"Stai pagando: **{operaio_sel}**")
            
            col3, col4 = st.columns(2)
            importo = col3.number_input("Importo Totale da Pagare (€)", min_value=0.0, step=10.0, key="p_imp_op")
            descrizione = col4.text_input("Descrizione / Metodo (es. Acconto, Bonifico)", key="p_desc_op")
            
            if st.form_submit_button("Salva Pagamento e Ripartisci"):
                if operaio_sel and importo > 0:
                    if 'df_raggruppato' in locals() and not df_raggruppato.empty:
                        data_str = data_p.strftime('%Y-%m-%d')
                        
                        # Logica di ripartizione
                        importo_residuo = float(importo)
                        righe_da_inserire = []
                        
                        # Iteriamo sui cantieri in cui ha lavorato
                        for i, row in df_raggruppato.iterrows():
                            cid = int(row['cantiere_id'])
                            quota_percentuale = row['Percentuale'] / 100
                            
                            # Se è l'ultimo record, gli diamo il resto per evitare errori di arrotondamento
                            if i == len(df_raggruppato) - 1:
                                importo_quota = importo_residuo
                            else:
                                importo_quota = round(float(importo) * quota_percentuale, 2)
                                importo_residuo -= importo_quota
                            
                            # Creiamo il record per questo cantiere
                            if importo_quota > 0:
                                righe_da_inserire.append({
                                    "data": data_str, 
                                    "tipo": "Operaio", 
                                    "riferimento": operaio_sel, 
                                    "cantiere_id": cid,
                                    "importo": importo_quota, 
                                    "descrizione": f"{descrizione} (Quota Cantiere)" if descrizione else "Quota Cantiere"
                                })
                        
                        # Inseriamo tutti i record in blocco
                        for riga in righe_da_inserire:
                            supabase.table("pagamenti").insert(riga).execute()
                            
                        st.success(f"Pagamento di € {importo:,.2f} registrato e ripartito su {len(righe_da_inserire)} cantieri!")
                        st.rerun()
                    else:
                        st.error("Impossibile ripartire: l'operaio non ha costi registrati nei cantieri.")
                else:
                    st.error("Seleziona un operaio e inserisci un importo valido.")
        
        st.divider()
        st.subheader("Elenco Pagamenti Operai (con Cantiere)")
        col_f1, col_f2 = st.columns(2)
        data_ini_p = col_f1.date_input("Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="f_ini_op")
        data_fin_p = col_f2.date_input("Al", value=datetime.date.today(), format="DD/MM/YYYY", key="f_fin_op")

        try:
            res = supabase.table("pagamenti").select("*").eq("tipo", "Operaio").gte("data", str(data_ini_p)).lte("data", str(data_fin_p)).execute()
            df_pag = pd.DataFrame(res.data)
            if not df_pag.empty:
                df_pag['data_it'] = df_pag['data'].apply(formatta_data_italiana)
                df_pag['cantiere_nome'] = df_pag['cantiere_id'].apply(lambda x: dict(opzioni_cantieri).get(x, "N/D") if pd.notnull(x) else "Generale")
                
                st.dataframe(df_pag[['id', 'data_it', 'riferimento', 'cantiere_nome', 'importo', 'descrizione']].rename(columns={'data_it': 'Data', 'riferimento': 'Operaio', 'cantiere_nome': 'Cantiere', 'importo': 'Importo (€)', 'descrizione': 'Descrizione'}), use_container_width=True)
                st.markdown(f"**Totale Pagato Operai nel periodo:** € {df_pag['importo'].sum():,.2f}")
                
                st.divider()
                pag_sel = st.selectbox("Seleziona ID Pagamento da eliminare", df_pag['id'].tolist(), key="del_pag_op")
                if st.button("Elimina Pagamento Selezionato", key="btn_del_pag_op"):
                    supabase.table("pagamenti").delete().eq("id", pag_sel).execute()
                    st.success("Pagamento eliminato!"); st.rerun()
            else:
                st.info("Nessun pagamento registrato per gli operai nel periodo selezionato.")
        except Exception as e:
            st.error(f"Errore: {e}")

    # --- TAB 2: PAGAMENTI FORNITORI ---
    with tab2:
        st.subheader("Registra Pagamento a Fornitore")
        
        col_sel1, col_sel2 = st.columns(2)
        fornitore_sel = col_sel1.selectbox("Fornitore", df_fornitori['nome'].tolist() if not df_fornitori.empty else [], key="p_forn_sel_pre")
        cantiere_sel = col_sel2.selectbox("Cantiere di riferimento", opzioni_cantieri, format_func=lambda x: x[0], key="p_cant_sel_pre")

        if fornitore_sel:
            cantiere_id = cantiere_sel[1] if cantiere_sel[1] != 0 else None
            
            query_costi = supabase.table("costo_materiali").select("*").eq("fornitore", fornitore_sel)
            if cantiere_id: query_costi = query_costi.eq("cantiere_id", cantiere_id)
            res_costi = query_costi.execute()
            
            query_pag = supabase.table("pagamenti").select("importo").eq("tipo", "Fornitore").eq("riferimento", fornitore_sel)
            if cantiere_id: query_pag = query_pag.eq("cantiere_id", cantiere_id)
            res_pag = query_pag.execute()
            tot_pagato = sum(float(r['importo']) for r in res_pag.data) if res_pag.data else 0.0

            if res_costi.data:
                df_fatture = pd.DataFrame(res_costi.data).sort_values(by="data")
                tot_costi = df_fatture['totale'].sum()
                saldo = tot_costi - tot_pagato
                
                st.info(f"**Situazione contabile:** Fatture: **€ {tot_costi:,.2f}** | Già pagato: **€ {tot_pagato:,.2f}** | **Saldo da pagare: € {saldo:,.2f}**")
                
                pagato_residuo = tot_pagato
                stati = []
                for index, row in df_fatture.iterrows():
                    importo_fattura = float(row['totale'])
                    if pagato_residuo >= importo_fattura:
                        stati.append("✅ Pagata")
                        pagato_residuo -= importo_fattura
                    elif pagato_residuo > 0:
                        stati.append(f"⚠️ Parziale (Residuo: € {importo_fattura - pagato_residuo:,.2f})")
                        pagato_residuo = 0
                    else:
                        stati.append("❌ Da Pagare")
                
                df_fatture['Stato'] = stati
                df_fatture['Data'] = df_fatture['data'].apply(formatta_data_italiana)
                
                with st.expander("🔍 Dettaglio Fatture del Fornitore per questo Cantiere", expanded=True):
                    st.dataframe(df_fatture[['Data', 'documento', 'imponibile', 'Stato']].rename(columns={
                        'documento': 'N. Documento', 'imponibile': 'Imponibile (€)'
                    }), use_container_width=True)
            else:
                st.info("Nessuna fattura registrata per questo fornitore/cantiere.")

        with st.form("form_pag_fornitore", clear_on_submit=True):
            col1, col2 = st.columns(2)
            data_p = col1.date_input("Data Pagamento", datetime.date.today(), format="DD/MM/YYYY", key="p_data_forn")
            st.write(f"Stai pagando: **{fornitore_sel}**")
            
            col3, col4 = st.columns(2)
            importo = col3.number_input("Importo (€)", min_value=0.0, step=10.0, key="p_imp_forn")
            descrizione = col4.text_input("Descrizione / Metodo", key="p_desc_forn")
            
            if st.form_submit_button("Salva Pagamento"):
                if fornitore_sel and importo > 0:
                    data_str = data_p.strftime('%Y-%m-%d')
                    dati_pag = {
                        "data": data_str, "tipo": "Fornitore", "riferimento": fornitore_sel, 
                        "importo": importo, "descrizione": descrizione
                    }
                    if cantiere_id: dati_pag["cantiere_id"] = cantiere_id
                    
                    supabase.table("pagamenti").insert(dati_pag).execute()
                    st.success("Pagamento registrato!"); st.rerun()
                else:
                    st.error("Seleziona un fornitore e un importo valido.")
        
        st.divider()
        st.subheader("Elenco Pagamenti Fornitori")
        col_f1, col_f2 = st.columns(2)
        data_ini_p = col_f1.date_input("Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="f_ini_forn")
        data_fin_p = col_f2.date_input("Al", value=datetime.date.today(), format="DD/MM/YYYY", key="f_fin_forn")

        try:
            res = supabase.table("pagamenti").select("*").eq("tipo", "Fornitore").gte("data", str(data_ini_p)).lte("data", str(data_fin_p)).execute()
            df_pag = pd.DataFrame(res.data)
            if not df_pag.empty:
                df_pag['data_it'] = df_pag['data'].apply(formatta_data_italiana)
                df_pag['cantiere_nome'] = df_pag['cantiere_id'].apply(lambda x: dict(opzioni_cantieri).get(x, "N/D") if pd.notnull(x) else "Generale")
                
                st.dataframe(df_pag[['id', 'data_it', 'riferimento', 'cantiere_nome', 'importo', 'descrizione']].rename(columns={'data_it': 'Data', 'riferimento': 'Fornitore', 'cantiere_nome': 'Cantiere', 'importo': 'Importo (€)', 'descrizione': 'Descrizione'}), use_container_width=True)
                st.markdown(f"**Totale Pagato Fornitori nel periodo:** € {df_pag['importo'].sum():,.2f}")
                
                st.divider()
                pag_sel = st.selectbox("Seleziona ID Pagamento da eliminare", df_pag['id'].tolist(), key="del_pag_forn")
                if st.button("Elimina Pagamento Selezionato", key="btn_del_pag_forn"):
                    supabase.table("pagamenti").delete().eq("id", pag_sel).execute()
                    st.success("Pagamento eliminato!"); st.rerun()
            else:
                st.info("Nessun pagamento registrato per i fornitori nel periodo selezionato.")
        except Exception as e:
            st.error(f"Errore: {e}")

    # --- TAB 3: PAGAMENTI AMMINISTRATIVI ---
    with tab3:
        with st.expander("➕ Registra Pagamento Amministrativo"):
            with st.form("form_pag_amm", clear_on_submit=True):
                col1, col2 = st.columns(2)
                data_p = col1.date_input("Data", datetime.date.today(), format="DD/MM/YYYY", key="p_data_amm")
                categoria_sel = col2.selectbox("Categoria", lista_categorie, key="p_cat_sel")
                
                col3, col4 = st.columns(2)
                importo = col3.number_input("Importo (€)", min_value=0.0, step=10.0, key="p_imp_amm")
                descrizione = col4.text_input("Descrizione / Metodo", key="p_desc_amm")
                
                if st.form_submit_button("Salva Pagamento"):
                    if categoria_sel and importo > 0:
                        data_str = data_p.strftime('%Y-%m-%d')
                        supabase.table("pagamenti").insert({
                            "data": data_str, "tipo": "Amministrativo", "riferimento": categoria_sel, 
                            "importo": importo, "descrizione": descrizione
                        }).execute()
                        st.success("Pagamento registrato!"); st.rerun()
                    else:
                        st.error("Seleziona una categoria e un importo valido.")
        
        st.divider()
        st.subheader("Elenco Pagamenti Amministrativi")
        col_f1, col_f2 = st.columns(2)
        data_ini_p = col_f1.date_input("Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="f_ini_amm")
        data_fin_p = col_f2.date_input("Al", value=datetime.date.today(), format="DD/MM/YYYY", key="f_fin_amm")

        try:
            res = supabase.table("pagamenti").select("*").eq("tipo", "Amministrativo").gte("data", str(data_ini_p)).lte("data", str(data_fin_p)).execute()
            df_pag = pd.DataFrame(res.data)
            if not df_pag.empty:
                df_pag['data_it'] = df_pag['data'].apply(formatta_data_italiana)
                st.dataframe(df_pag[['id', 'data_it', 'riferimento', 'importo', 'descrizione']].rename(columns={'data_it': 'Data', 'riferimento': 'Categoria', 'importo': 'Importo (€)', 'descrizione': 'Descrizione'}), use_container_width=True)
                st.markdown(f"**Totale Pagato Amministrativi nel periodo:** € {df_pag['importo'].sum():,.2f}")
                
                st.divider()
                pag_sel = st.selectbox("Seleziona ID Pagamento da eliminare", df_pag['id'].tolist(), key="del_pag_amm")
                if st.button("Elimina Pagamento Selezionato", key="btn_del_pag_amm"):
                    supabase.table("pagamenti").delete().eq("id", pag_sel).execute()
                    st.success("Pagamento eliminato!"); st.rerun()
            else:
                st.info("Nessun pagamento amministrativo registrato nel periodo selezionato.")
        except Exception as e:
            st.error(f"Errore: {e}")

def page_costi():
    torna_alla_home()
    st.title("📉 Inserimento Costi")
    try:
        df_cantieri = get_cantieri()
        df_operai = get_operai()
        df_fornitori = get_fornitori()
    except:
        st.error("Errore di connessione al database.")
        return
    if df_cantieri.empty:
        st.warning("Devi prima creare un cantiere!")
        return

    if "modifica_costo_attiva" not in st.session_state: st.session_state.modifica_costo_attiva = False
    if "costo_da_modificare" not in st.session_state: st.session_state.costo_da_modificare = None

    tab1, tab2, tab3 = st.tabs(["Costo Personale", "Costo Materiale", "Costo Amministrativo"])
    
    with tab1:
        st.subheader("Registra Ore Lavorate")
        col1, col2 = st.columns(2)
        data_m = col1.date_input("Data", datetime.date.today(), format="DD/MM/YYYY", key="data_manodopera")
        cantiere_m = col2.selectbox("Cantiere", df_cantieri['id'].tolist(), format_func=lambda x: df_cantieri[df_cantieri['id']==x]['indirizzo'].values[0], key="cant_manodopera")
        
        if not df_operai.empty:
            col3, col4 = st.columns(2)
            lista_nomi_operai = df_operai['nome'].tolist()
            operaio_sel = col3.selectbox("Operaio", lista_nomi_operai, key="op_manodopera")
            
            if operaio_sel:
                match_operaio = df_operai[df_operai['nome'] == operaio_sel]
                if not match_operaio.empty:
                    tipo_operaio = match_operaio['tipo'].values[0]
                    col3.info(f"Tipo: **{tipo_operaio}**")
                    
                    costo_standard = match_operaio['costo_orario'].values[0]
                    costo_orario = col4.number_input("Costo Orario (€)", min_value=0.0, step=1.0, value=float(costo_standard), key=f"costo_orario_{operaio_sel}")
                else:
                    costo_orario = col4.number_input("Costo Orario (€)", min_value=0.0, step=1.0, value=0.0, key="costo_orario_vuoto")
                    
                ore = st.number_input("Ore Lavorate", min_value=0.0, step=0.5, key="ore_lavorate")
                descrizione_lavori = st.text_input("Descrizione Lavori Eseguiti", key="desc_lavori")
                
                if st.button("Salva Costo Personale", type="primary", key="btn_salva_manodopera"):
                    if ore > 0:
                        totale = float(ore) * float(costo_orario)
                        data_formattata = data_m.strftime('%Y-%m-%d')
                        
                        dati_da_salvare = {
                            "data": data_formattata, 
                            "cantiere_id": int(cantiere_m), 
                            "operaio": str(operaio_sel), 
                            "descrizione": str(descrizione_lavori) if descrizione_lavori else "", 
                            "ore": round(float(ore), 2), 
                            "costo_orario": round(float(costo_orario), 2), 
                            "totale": round(totale, 2)
                        }
                        try:
                            supabase.table("costo_manodopera").insert(dati_da_salvare).execute()
                            st.success("Costo personale registrato!"); st.rerun()
                        except Exception as e:
                            st.error(f"Errore durante il salvataggio: {e}")
                            st.write("Dati inviati al database:", dati_da_salvare)
                    else:
                        st.error("Inserisci almeno un'ora.")
        else: 
            st.info("Nessun operaio in anagrafica. Aggiungine uno dalla pagina 'Anagrafiche'.")

    with tab2:
        with st.form("form_materiali", clear_on_submit=True):
            st.subheader("Registra Acquisto Materiale")
            col1, col2 = st.columns(2)
            data_mat = col1.date_input("Data", datetime.date.today(), format="DD/MM/YYYY", key="data_materiale")
            cantiere_mat = col2.selectbox("Cantiere", df_cantieri['id'].tolist(), format_func=lambda x: df_cantieri[df_cantieri['id']==x]['indirizzo'].values[0], key="cant_materiale")
            if not df_fornitori.empty:
                col3, col4 = st.columns(2)
                fornitore_sel = col3.selectbox("Fornitore", df_fornitori['nome'].tolist(), key="fornitore_materiale")
                documento = col4.text_input("N. Documento / Fattura", key="documento_materiale")
                col5, col6 = st.columns(2)
                imponibile = col5.number_input("Imponibile (€)", min_value=0.0, step=10.0, key="imponibile")
                iva = col6.number_input("Aliquota IVA (%)", min_value=0.0, value=22.0, step=1.0, key="iva_materiale")
            else:
                st.info("Nessun fornitore in anagrafica.")
                fornitore_sel = None
            if st.form_submit_button("Salva Costo Materiale"):
                if fornitore_sel:
                    totale = imponibile + (imponibile * iva / 100)
                    data_formattata = data_mat.strftime('%Y-%m-%d')
                    supabase.table("costo_materiali").insert({"data": data_formattata, "cantiere_id": cantiere_mat, "fornitore": fornitore_sel, "documento": documento, "imponibile": imponibile, "iva": iva, "totale": totale}).execute()
                    st.success("Costo materiale registrato!"); st.rerun()

    with tab3:
        st.subheader("Registra Costo Amministrativo")
        try:
            res_cat = supabase.table("categorie_amministrative").select("nome").execute()
            df_cat = pd.DataFrame(res_cat.data)
        except: df_cat = pd.DataFrame()
        with st.form("form_amministrativo", clear_on_submit=True):
            col1, col2 = st.columns(2)
            data_amm = col1.date_input("Data", datetime.date.today(), format="DD/MM/YYYY", key="data_amm")
            if not df_cat.empty:
                desc_amm = col2.selectbox("Categoria Spesa", df_cat['nome'].tolist(), key="desc_amm")
            else:
                st.warning("Nessuna categoria disponibile.")
                desc_amm = None
            importo_amm = st.number_input("Importo (€)", min_value=0.0, step=10.0, key="importo_amm")
            if st.form_submit_button("Salva Costo Amministrativo"):
                if desc_amm and importo_amm > 0:
                    data_formattata = data_amm.strftime('%Y-%m-%d')
                    supabase.table("costo_amministrativo").insert({"data": data_formattata, "descrizione": desc_amm, "importo": importo_amm}).execute()
                    st.success("Costo amministrativo registrato!"); st.rerun()

    st.divider()

    if st.session_state.modifica_costo_attiva and st.session_state.costo_da_modificare:
        id_unico = st.session_state.costo_da_modificare
        tipo_costo = id_unico.split("-")[0]
        real_id = int(id_unico.split("-")[1])
        with st.container():
            st.subheader(f"✏️ Modifica Costo ID: {real_id}")
            if tipo_costo == "M":
                res = supabase.table("costo_manodopera").select("*").eq("id", real_id).execute()
                if res.data:
                    row = res.data[0]
                    with st.form("mod_man"):
                        m_ore = st.number_input("Ore", value=float(row['ore']))
                        m_costo = st.number_input("Costo Orario", value=float(row['costo_orario']))
                        m_desc = st.text_input("Descrizione", value=row['descrizione'] or "")
                        if st.form_submit_button("Salva"):
                            supabase.table("costo_manodopera").update({"ore": m_ore, "costo_orario": m_costo, "descrizione": m_desc, "totale": m_ore*m_costo}).eq("id", real_id).execute()
                            st.session_state.modifica_costo_attiva = False; st.rerun()
                        if st.form_submit_button("Elimina"):
                            supabase.table("costo_manodopera").delete().eq("id", real_id).execute()
                            st.session_state.modifica_costo_attiva = False; st.rerun()
            elif tipo_costo == "Mat":
                res = supabase.table("costo_materiali").select("*").eq("id", real_id).execute()
                if res.data:
                    row = res.data[0]
                    with st.form("mod_mat"):
                        m_imp = st.number_input("Imponibile", value=float(row['imponibile']))
                        m_iva = st.number_input("IVA %", value=float(row['iva']))
                        if st.form_submit_button("Salva"):
                            tot = m_imp + (m_imp*m_iva/100)
                            supabase.table("costo_materiali").update({"imponibile": m_imp, "iva": m_iva, "totale": tot}).eq("id", real_id).execute()
                            st.session_state.modifica_costo_attiva = False; st.rerun()
                        if st.form_submit_button("Elimina"):
                            supabase.table("costo_materiali").delete().eq("id", real_id).execute()
                            st.session_state.modifica_costo_attiva = False; st.rerun()
            elif tipo_costo == "Amm":
                res = supabase.table("costo_amministrativo").select("*").eq("id", real_id).execute()
                if res.data:
                    row = res.data[0]
                    with st.form("mod_amm"):
                        m_imp = st.number_input("Importo", value=float(row['importo']))
                        if st.form_submit_button("Salva"):
                            supabase.table("costo_amministrativo").update({"importo": m_imp}).eq("id", real_id).execute()
                            st.session_state.modifica_costo_attiva = False; st.rerun()
                        if st.form_submit_button("Elimina"):
                            supabase.table("costo_amministrativo").delete().eq("id", real_id).execute()
                            st.session_state.modifica_costo_attiva = False; st.rerun()
            if st.button("Annulla Modifica"): st.session_state.modifica_costo_attiva = False; st.session_state.costo_da_modificare = None; st.rerun()
        st.divider()

    st.subheader("📋 Elenco Costi Registrati")
    with st.expander("🔍 Filtra i costi", expanded=True):
        col_f1, col_f2, col_f3, col_f4 = st.columns(4)
        filtro_testo = col_f1.text_input("Cerca", placeholder="Scrivi qui...")
        filtro_tipo = col_f2.selectbox("Tipo", ["Tutti", "Personale", "Materiale", "Amministrativo"])
        data_inizio = col_f3.date_input("Dal", value=datetime.date.today().replace(month=1, day=1), format="DD/MM/YYYY")
        data_fine = col_f4.date_input("Al", value=datetime.date.today(), format="DD/MM/YYYY")

    costi_list = []
    try:
        if filtro_tipo in ["Tutti", "Personale"]:
            res = supabase.table("costo_manodopera").select("*").gte("data", str(data_inizio)).lte("data", str(data_fine)).execute()
            for r in res.data: costi_list.append({"ID_Unico": f"M-{r['id']}", "Tipo": "Personale", "Data": r['data'], "Cantiere": r['cantiere_id'], "Descrizione": r['operaio'] + " " + (r['descrizione'] or ""), "Totale": r['totale']})
        if filtro_tipo in ["Tutti", "Materiale"]:
            res = supabase.table("costo_materiali").select("*").gte("data", str(data_inizio)).lte("data", str(data_fine)).execute()
            for r in res.data: costi_list.append({"ID_Unico": f"Mat-{r['id']}", "Tipo": "Materiale", "Data": r['data'], "Cantiere": r['cantiere_id'], "Descrizione": r['fornitore'], "Totale": r['imponibile']})
        if filtro_tipo in ["Tutti", "Amministrativo"]:
            res = supabase.table("costo_amministrativo").select("*").gte("data", str(data_inizio)).lte("data", str(data_fine)).execute()
            for r in res.data: costi_list.append({"ID_Unico": f"Amm-{r['id']}", "Tipo": "Amministrativo", "Data": r['data'], "Cantiere": "Generale", "Descrizione": r['descrizione'], "Totale": r['importo']})
    except Exception as e:
        st.error(f"Errore caricamento costi: {e}")

    if not costi_list:
        st.info("Nessun costo trovato.")
    else:
        df_costi = pd.DataFrame(costi_list).sort_values("Data", ascending=False)
        cant_map = {r['id']: r['indirizzo'] for r in df_cantieri.to_dict('records')}
        df_costi['Cantiere'] = df_costi['Cantiere'].apply(lambda x: cant_map.get(x, x) if isinstance(x, int) else x)
        
        if filtro_testo:
            mask = (df_costi['Cantiere'].astype(str).str.contains(filtro_testo, case=False, na=False) | df_costi['Descrizione'].astype(str).str.contains(filtro_testo, case=False, na=False))
            df_costi = df_costi[mask]

        if df_costi.empty:
            st.info("Nessun costo trovato con questi filtri.")
        else:
            for index, row in df_costi.iterrows():
                col_dati, col_btn = st.columns([8, 2])
                with col_dati: st.markdown(f"**{row['Tipo']}** | {formatta_data_italiana(row['Data'])} | {row['Cantiere']} | {row['Descrizione']} | **€ {row['Totale']:,.2f}**")
                with col_btn:
                    if st.button("✏️ Modifica", key=f"mod_{row['ID_Unico']}"):
                        st.session_state.modifica_costo_attiva = True; st.session_state.costo_da_modificare = row['ID_Unico']; st.rerun()
            
            st.divider()
            totale_filtrato = df_costi['Totale'].sum()
            st.markdown(f"### Totale dei costi filtrati: **€ {totale_filtrato:,.2f}**")
            
            if st.button("📄 Esporta Risultati in PDF", type="primary", key="btn_export_pdf_costi"):
                try:
                    filename = f"Riepilogo_Costi_{datetime.date.today()}.pdf"
                    doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                    elements = []
                    styles = getSampleStyleSheet()
                    style_cell = ParagraphStyle('cell_style', parent=styles['Normal'], fontSize=8, leading=10, alignment=0)
                    
                    elements.append(Paragraph(f"Riepilogo Costi dal {formatta_data_italiana(data_inizio)} al {formatta_data_italiana(data_fine)}", styles['Title']))
                    elements.append(Spacer(1, 12))
                    
                    data_rows = [["Tipo", "Data", "Cantiere", "Descrizione", "Totale (€)"]]
                    for _, row in df_costi.iterrows():
                        data_rows.append([row['Tipo'], formatta_data_italiana(row['Data']), Paragraph(row['Cantiere'], style_cell), Paragraph(row['Descrizione'], style_cell), f"{row['Totale']:,.2f}"])
                    data_rows.append(["", "", "", "TOTALE GENERALE", f"{totale_filtrato:,.2f}"])
                    
                    t = Table(data_rows, colWidths=[80, 70, 180, 200, 80], repeatRows=1)
                    t.setStyle(TableStyle([
                        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#2C3E50")),
                        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                        ('BACKGROUND', (0, 1), (-1, -2), colors.HexColor("#F4F6F7")),
                        ('GRID', (0, 0), (-1, -1), 1, colors.HexColor("#BDC3C7")),
                        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
                    ]))
                    elements.append(t)
                    doc.build(elements)
                    st.success(f"PDF generato con successo: {filename}")
                    with open(filename, "rb") as f: st.download_button("⬇️ Scarica il PDF", data=f, file_name=filename, mime="application/pdf")
                except Exception as e: st.error(f"Errore PDF: {e}")

def page_incassi():
    torna_alla_home()
    st.title("💰 Gestione Incassi")
    df_cantieri = get_cantieri()
    if df_cantieri.empty:
        st.warning("Devi prima creare un cantiere!")
        return

    if "modifica_incasso_attiva" not in st.session_state: st.session_state.modifica_incasso_attiva = False
    if "incasso_da_modificare" not in st.session_state: st.session_state.incasso_da_modificare = None

    with st.expander("➕ Registra Nuovo Incasso"):
        with st.form("nuovo_incasso", clear_on_submit=True):
            col1, col2 = st.columns(2)
            data_i = col1.date_input("Data Fattura", datetime.date.today(), format="DD/MM/YYYY", key="data_incasso")
            cantiere_i = col2.selectbox("Cantiere", df_cantieri['id'].tolist(), format_func=lambda x: df_cantieri[df_cantieri['id']==x]['indirizzo'].values[0], key="cant_incasso")
            
            col3, col4, col5 = st.columns(3)
            fattura = col3.text_input("N. Fattura", key="num_fattura")
            imponibile = col4.number_input("Imponibile (€)", min_value=0.0, step=100.0, key="imp_incasso")
            iva = col5.number_input("Aliquota IVA (%)", min_value=0.0, value=22.0, step=1.0, key="iva_incasso")
            
            if st.form_submit_button("Salva Incasso"):
                totale = imponibile + (imponibile * iva / 100)
                data_formattata = data_i.strftime('%Y-%m-%d')
                supabase.table("incassi").insert({
                    "data": data_formattata, "cantiere_id": cantiere_i, "fattura": fattura, 
                    "imponibile": imponibile, "iva": iva, "totale": totale
                }).execute()
                st.success("Incasso registrato!"); st.rerun()

    st.divider()

    with st.expander("🔍 Filtra gli incassi", expanded=True):
        col_f1, col_f2, col_f3 = st.columns(3)
        data_inizio_f = col_f1.date_input("Dal", value=datetime.date.today().replace(month=1, day=1), format="DD/MM/YYYY", key="inc_data_inizio")
        data_fine_f = col_f2.date_input("Al", value=datetime.date.today(), format="DD/MM/YYYY", key="inc_data_fine")
        
        opzioni_cantieri = ["Tutti i cantieri"] + [f"{row['id']} - {row['indirizzo']}" for _, row in df_cantieri.iterrows()]
        filtro_cantiere = col_f3.selectbox("Cantiere", opzioni_cantieri, key="inc_filtro_cantiere")

    if st.session_state.modifica_incasso_attiva and st.session_state.incasso_da_modificare:
        id_incasso = st.session_state.incasso_da_modificare
        res_inc = supabase.table("incassi").select("*").eq("id", id_incasso).execute()
        
        if not res_inc.data:
            st.warning("Questo incasso non esiste più. La modifica è stata annullata.")
            st.session_state.modifica_incasso_attiva = False
            st.session_state.incasso_da_modificare = None
        else:
            inc_data = res_inc.data[0]
            st.subheader(f"✏️ Modifica Incasso ID: {id_incasso}")
            
            with st.form("form_modifica_incasso"):
                col1, col2 = st.columns(2)
                try: default_date = datetime.datetime.strptime(str(inc_data['data'])[:10], "%Y-%m-%d").date()
                except: default_date = datetime.date.today()
                
                m_data = col1.date_input("Data Fattura", value=default_date, format="DD/MM/YYYY")
                idx_cant = df_cantieri['id'].tolist().index(inc_data['cantiere_id']) if inc_data['cantiere_id'] in df_cantieri['id'].tolist() else 0
                m_cantiere = col2.selectbox("Cantiere", df_cantieri['id'].tolist(), index=idx_cant, format_func=lambda x: df_cantieri[df_cantieri['id']==x]['indirizzo'].values[0])
                
                col3, col4, col5 = st.columns(3)
                m_fattura = col3.text_input("N. Fattura", value=inc_data['fattura'])
                m_imponibile = col4.number_input("Imponibile (€)", value=float(inc_data['imponibile']), step=100.0)
                m_iva = col5.number_input("Aliquota IVA (%)", value=float(inc_data['iva']), step=1.0)
                
                col_btn1, col_btn2, col_btn3 = st.columns(3)
                if col_btn1.form_submit_button("Salva Modifiche", type="primary"):
                    nuovo_totale = m_imponibile + (m_imponibile * m_iva / 100)
                    data_formattata = m_data.strftime('%Y-%m-%d')
                    supabase.table("incassi").update({
                        "data": data_formattata, "cantiere_id": m_cantiere, "fattura": m_fattura,
                        "imponibile": m_imponibile, "iva": m_iva, "totale": nuovo_totale
                    }).eq("id", id_incasso).execute()
                    st.session_state.modifica_incasso_attiva = False
                    st.session_state.incasso_da_modificare = None
                    st.success("Incasso aggiornato!"); st.rerun()
                    
                if col_btn2.form_submit_button("Elimina Incasso", type="secondary"):
                    supabase.table("incassi").delete().eq("id", id_incasso).execute()
                    st.session_state.modifica_incasso_attiva = False
                    st.session_state.incasso_da_modificare = None
                    st.success("Incasso eliminato!"); st.rerun()
                    
                if col_btn3.form_submit_button("Annulla"):
                    st.session_state.modifica_incasso_attiva = False
                    st.session_state.incasso_da_modificare = None
                    st.rerun()
            st.divider()

    try:
        res = supabase.table("incassi").select("*").gte("data", str(data_inizio_f)).lte("data", str(data_fine_f)).execute()
        df = pd.DataFrame(res.data)
    except Exception as e:
        st.error(f"Errore caricamento incassi: {e}")
        return

    if df.empty:
        st.info("Nessun incasso trovato nel periodo selezionato.")
    else:
        cant_map = {r['id']: r['indirizzo'] for r in df_cantieri.to_dict('records')}
        df['Cantiere'] = df['cantiere_id'].apply(lambda x: cant_map.get(x, "Sconosciuto"))
        
        if filtro_cantiere != "Tutti i cantieri":
            cid_filtro = int(filtro_cantiere.split(" - ")[0])
            df = df[df['cantiere_id'] == cid_filtro]
            
        if df.empty:
            st.info("Nessun incasso trovato con questi filtri.")
        else:
            df = df.sort_values("data", ascending=False)
            for _, row in df.iterrows():
                col_dati, col_btn = st.columns([8, 2])
                with col_dati:
                    data_it = formatta_data_italiana(row['data'])
                    st.markdown(f"**{data_it}** | {row['Cantiere']} | Fattura: **{row['fattura']}** | Imponibile: € {row['imponibile']:,.2f} | IVA: {row['iva']}% | **Totale: € {row['totale']:,.2f}**")
                with col_btn:
                    if st.button("✏️ Modifica", key=f"mod_inc_{row['id']}"):
                        st.session_state.modifica_incasso_attiva = True
                        st.session_state.incasso_da_modificare = row['id']
                        st.rerun()
            
            st.divider()
            st.markdown(f"### Totale Incassi Filtrati: **€ {df['totale'].sum():,.2f}** (Imponibile: € {df['imponibile'].sum():,.2f})")

def page_avanzamento():
    torna_alla_home()
    st.title("📈 Avanzamento Lavori (Calcolo Automatico)")
    st.write("L'avanzamento lavori è calcolato in base agli incassi rispetto all'importo contrattuale.")
    try:
        res_cant = supabase.table("preventivi").select("*").eq("stato", "Attivo").execute()
        df = pd.DataFrame(res_cant.data)
        if df.empty: st.info("Nessun cantiere attivo presente."); return
        res_inc = supabase.table("incassi").select("cantiere_id, imponibile").execute()
        df_inc = pd.DataFrame(res_inc.data)
        incassi_dict = df_inc.groupby('cantiere_id')['imponibile'].sum().to_dict() if not df_inc.empty else {}
        df['Totale_Incassato'] = df['id'].apply(lambda x: float(incassi_dict.get(x, 0)))
        df['Percentuale'] = df.apply(lambda row: (row['Totale_Incassato'] / row['importo_contratto'] * 100) if row['importo_contratto'] > 0 else 0, axis=1)
        df_visual = df.copy()
        df_visual['importo_contratto'] = df_visual['importo_contratto'].apply(lambda x: f"€ {x:,.2f}")
        df_visual['Totale_Incassato'] = df_visual['Totale_Incassato'].apply(lambda x: f"€ {x:,.2f}")
        df_visual['Percentuale'] = df_visual['Percentuale'].apply(lambda x: f"{x:.1f}%")
        st.dataframe(df_visual[['indirizzo', 'importo_contratto', 'Totale_Incassato', 'Percentuale']].rename(columns={'indirizzo':'Cantiere', 'importo_contratto':'Importo Contratto'}), use_container_width=True)
        st.divider(); st.subheader("Dettaglio Visivo")
        for index, row in df.iterrows():
            perc = (row['Totale_Incassato'] / row['importo_contratto'] * 100) if row['importo_contratto'] > 0 else 0
            st.markdown(f"**{row['indirizzo']}** - {perc:.1f}%"); st.progress(min(perc / 100, 1.0))
    except Exception as e: st.error(f"Errore: {e}")

def page_bilanci():
    torna_alla_home()
    st.title("⚖️ Bilanci per Cantiere")
    with st.expander("🔍 Filtri", expanded=True):
        col1, col2, col3 = st.columns([1, 1, 1])
        data_inizio = col1.date_input("Dal", value=datetime.date.today().replace(month=1, day=1), format="DD/MM/YYYY", key="bil_data_inizio")
        data_fine = col2.date_input("Al", value=datetime.date.today(), format="DD/MM/YYYY", key="bil_data_fine")
        includi_esterne = col3.checkbox("Includi operai esterni", value=True, key="bil_includi_esterne")
    if data_inizio > data_fine: st.error("La data 'Dal' non può essere successiva alla data 'Al'."); return
    
    try:
        ripartizione = calcola_quote_amministrative(str(data_inizio), str(data_fine), includi_esterne)
        quote_amm, tot_amm, tot_amm_ripartito, tot_ore, ore_per_cantiere = ripartizione['quote'], ripartizione['tot_amm'], ripartizione['tot_amm_ripartito'], ripartizione['tot_ore'], ripartizione['ore_per_cantiere']
        res_prev = supabase.table("preventivi").select("id, indirizzo, stato").execute()
        df_cantieri = pd.DataFrame(res_prev.data)
        res_inc = supabase.table("incassi").select("cantiere_id, imponibile").gte("data", str(data_inizio)).lte("data", str(data_fine)).execute()
        inc_dict = pd.DataFrame(res_inc.data).groupby('cantiere_id')['imponibile'].sum().to_dict() if res_inc.data else {}
        res_man = supabase.table("costo_manodopera").select("cantiere_id, totale").gte("data", str(data_inizio)).lte("data", str(data_fine)).execute()
        man_dict = pd.DataFrame(res_man.data).groupby('cantiere_id')['totale'].sum().to_dict() if res_man.data else {}
        res_mat = supabase.table("costo_materiali").select("cantiere_id, imponibile").gte("data", str(data_inizio)).lte("data", str(data_fine)).execute()
        mat_dict = pd.DataFrame(res_mat.data).groupby('cantiere_id')['imponibile'].sum().to_dict() if res_mat.data else {}
        
        righe = []
        for _, cant in df_cantieri.iterrows():
            cid = int(cant['id']); inc = float(inc_dict.get(cid, 0)); pers = float(man_dict.get(cid, 0)); mat = float(mat_dict.get(cid, 0)); quota = float(quote_amm.get(cid, 0)); ore = float(ore_per_cantiere.get(cid, 0))
            if inc == 0 and pers == 0 and mat == 0 and quota == 0 and ore == 0: continue
            costi_totali = pers + mat + quota; bilancio = inc - costi_totali
            righe.append({'Cantiere': cant['indirizzo'], 'Stato': cant['stato'], 'Ore': ore, 'Incassi': inc, 'Costi Personale': pers, 'Costi Materiali': mat, 'Quota Amm.': quota, 'Costi Totali': costi_totali, 'Bilancio': bilancio, 'Margine %': (bilancio / inc * 100) if inc > 0 else 0})
        
        if not righe: st.info("Nessun cantiere con movimenti."); return
        df_bilancio = pd.DataFrame(righe).sort_values('Bilancio', ascending=False)
        
        tot_inc, tot_pers, tot_mat, tot_quota, tot_costi, tot_bilancio = df_bilancio['Incassi'].sum(), df_bilancio['Costi Personale'].sum(), df_bilancio['Costi Materiali'].sum(), df_bilancio['Quota Amm.'].sum(), df_bilancio['Costi Totali'].sum(), df_bilancio['Bilancio'].sum()
        tot_ore_tab = df_bilancio['Ore'].sum()
        
        st.markdown("### 📊 Sintesi del Periodo")
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Incassi", f"€ {tot_inc:,.2f}"); k2.metric("Costi Totali", f"€ {tot_costi:,.2f}", delta_color="inverse"); k3.metric("Bilancio", f"€ {tot_bilancio:,.2f}", delta_color="normal" if tot_bilancio >= 0 else "inverse"); k4.metric("Ore Totali", f"{tot_ore_tab:,.1f} h")
        st.divider()
        
        df_visual = df_bilancio.copy()
        for col in ['Ore']: df_visual[col] = df_visual[col].apply(lambda x: f"{x:,.1f}")
        for col in ['Incassi', 'Costi Personale', 'Costi Materiali', 'Quota Amm.', 'Costi Totali', 'Bilancio']: df_visual[col] = df_visual[col].apply(lambda x: f"€ {x:,.2f}")
        df_visual['Margine %'] = df_visual['Margine %'].apply(lambda x: f"{x:.1f}%")
        
        riga_tot = pd.DataFrame([{'Cantiere': 'TOTALE', 'Stato': '', 'Ore': f"{tot_ore_tab:,.1f}", 'Incassi': f"€ {tot_inc:,.2f}", 'Costi Personale': f"€ {tot_pers:,.2f}", 'Costi Materiali': f"€ {tot_mat:,.2f}", 'Quota Amm.': f"€ {tot_quota:,.2f}", 'Costi Totali': f"€ {tot_costi:,.2f}", 'Bilancio': f"€ {tot_bilancio:,.2f}", 'Margine %': f"{(tot_bilancio / tot_inc * 100) if tot_inc > 0 else 0:.1f}%"}])
        st.dataframe(pd.concat([df_visual, riga_tot], ignore_index=True), use_container_width=True)
        
        st.info(f"💡 **Ripartizione costi amministrativi:** € {tot_amm:,.2f} totali, di cui € {tot_amm_ripartito:,.2f} ripartiti in base a {tot_ore:,.1f} ore.")
        st.divider()
        
        st.subheader("📈 Bilancio per Cantiere (grafico)")
        fig, ax = plt.subplots(figsize=(10, max(3, len(df_bilancio) * 0.5)))
        bars = ax.barh(df_bilancio['Cantiere'], df_bilancio['Bilancio'], color=['#27AE60' if b >= 0 else '#E74C3C' for b in df_bilancio['Bilancio']])
        ax.axvline(0, color='black', linewidth=0.8); ax.grid(True, axis='x', linestyle='--', alpha=0.5)
        for bar, val in zip(bars, df_bilancio['Bilancio']):
            ax.text(val + (5 if val >= 0 else -5), bar.get_y() + bar.get_height()/2, f"€ {val:,.0f}", va='center', ha='left' if val >= 0 else 'right', fontsize=8)
        max_v, min_v = max(df_bilancio['Bilancio']), min(df_bilancio['Bilancio']); margine = (max_v - min_v) * 0.15 if (max_v - min_v) > 0 else 100
        ax.set_xlim(min_v - margine, max_v + margine); plt.tight_layout(); st.pyplot(fig)
        st.divider()
        
        st.subheader("📄 Esporta Bilancio in PDF")
        if st.button("📄 Genera PDF Bilancio", type="primary", key="btn_export_bilanci_pdf"):
            try:
                img_buffer = io.BytesIO()
                fig.savefig(img_buffer, format='png', bbox_inches='tight', dpi=150)
                img_buffer.seek(0)

                filename = f"Bilancio_Cantieri_{datetime.date.today()}.pdf"
                doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                elements = []
                styles = getSampleStyleSheet()
                style_cell = ParagraphStyle('cell_bil', parent=styles['Normal'], fontSize=7, leading=9, alignment=0)
                style_num = ParagraphStyle('num_bil', parent=styles['Normal'], fontSize=7, leading=9, alignment=2)
                
                elements.append(Paragraph(f"Bilancio Cantieri dal {formatta_data_italiana(data_inizio)} al {formatta_data_italiana(data_fine)}", styles['Title']))
                elements.append(Spacer(1, 12))
                
                data_rows = [["Cantiere", "Stato", "Ore", "Incassi (€)", "Pers. (€)", "Mat. (€)", "Quota Amm. (€)", "Costi Tot. (€)", "Bilancio (€)", "Marg. %"]]
                for _, r in df_bilancio.iterrows():
                    data_rows.append([Paragraph(r['Cantiere'], style_cell), r['Stato'], f"{r['Ore']:,.1f}", Paragraph(f"{r['Incassi']:,.2f}", style_num), Paragraph(f"{r['Costi Personale']:,.2f}", style_num), Paragraph(f"{r['Costi Materiali']:,.2f}", style_num), Paragraph(f"{r['Quota Amm.']:,.2f}", style_num), Paragraph(f"{r['Costi Totali']:,.2f}", style_num), Paragraph(f"{r['Bilancio']:,.2f}", style_num), f"{r['Margine %']:.1f}%"])
                
                data_rows.append([Paragraph("<b>TOTALE</b>", style_cell), "", f"{tot_ore_tab:,.1f}", Paragraph(f"<b>{tot_inc:,.2f}</b>", style_num), Paragraph(f"<b>{tot_pers:,.2f}</b>", style_num), Paragraph(f"<b>{tot_mat:,.2f}</b>", style_num), Paragraph(f"<b>{tot_quota:,.2f}</b>", style_num), Paragraph(f"<b>{tot_costi:,.2f}</b>", style_num), Paragraph(f"<b>{tot_bilancio:,.2f}</b>", style_num), f"{(tot_bilancio / tot_inc * 100) if tot_inc > 0 else 0:.1f}%"])
                
                t = Table(data_rows, colWidths=[140, 45, 40, 65, 65, 65, 65, 65, 65, 45], repeatRows=1)
                style_cmds = [('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#2C3E50")), ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke), ('ALIGN', (0, 0), (-1, -1), 'CENTER'), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'), ('FONTSIZE', (0, 0), (-1, 0), 8), ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7")), ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'), ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#ECF0F1"))]
                for i, (_, r) in enumerate(df_bilancio.iterrows(), start=1):
                    style_cmds.append(('BACKGROUND', (8, i), (8, i), colors.HexColor("#D5F4E6") if r['Bilancio'] >= 0 else colors.HexColor("#FADBD8")))
                t.setStyle(TableStyle(style_cmds)); elements.append(t)
                elements.append(Spacer(1, 20))
                
                img = Image(img_buffer, width=700, height=280)
                elements.append(img)
                
                elements.append(Spacer(1, 12))
                elements.append(Paragraph(f"<b>Nota:</b> € {tot_amm_ripartito:,.2f} di costi amministrativi ripartiti su {tot_ore:,.1f} ore.", styles['Normal']))
                
                doc.build(elements)
                st.success(f"PDF generato: {filename}")
                with open(filename, "rb") as f: st.download_button("⬇️ Scarica il PDF", data=f, file_name=filename, mime="application/pdf")
            except Exception as e: st.error(f"Errore PDF: {e}")
    except Exception as e: st.error(f"Errore nel calcolo bilanci: {e}")

def page_riepilogo():
    torna_alla_home()
    st.title("📊 Riepilogo e Grafici")
    
    # --- SEZIONE 1: REPORT COSTI DETTAGLIATO ---
    st.subheader("📋 Report Costi Dettagliato")
    st.write("Filtra per periodo, Cantiere, Tipo di Costo e Descrizione per un'analisi approfondita.")

    col_d1, col_d2 = st.columns(2)
    data_inizio_report = col_d1.date_input("Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="data_inizio_report")
    data_fine_report = col_d2.date_input("Al", value=datetime.date.today(), format="DD/MM/YYYY", key="data_fine_report")

    col_r1, col_r2 = st.columns(2)
    try:
        df_cantieri = get_cantieri()
    except:
        df_cantieri = pd.DataFrame()

    opzioni_cantieri = ["Tutti i cantieri"] + [f"{row['id']} - {row['indirizzo']}" for _, row in df_cantieri.iterrows()] if not df_cantieri.empty else ["Tutti i cantieri"]
    filtro_cantiere = col_r1.selectbox("Seleziona Cantiere", opzioni_cantieri, key="filtro_cantiere_report")
    filtro_descrizione = col_r2.text_input("Cerca nella Descrizione", placeholder="Es. massetto, fattura...", key="filtro_desc_report")
    
    costi_list = []
    try:
        res = supabase.table("costo_manodopera").select("*").gte("data", str(data_inizio_report)).lte("data", str(data_fine_report)).execute()
        for r in res.data:
            if filtro_cantiere != "Tutti i cantieri" and str(r['cantiere_id']) != filtro_cantiere.split(" - ")[0]: continue
            desc = r['operaio'] + " " + (r['descrizione'] or "")
            if filtro_descrizione and filtro_descrizione.lower() not in desc.lower(): continue
            costi_list.append({"Tipo": "Personale", "Data": r['data'], "Cantiere": r['cantiere_id'], "Descrizione": desc, "Importo": r['totale']})
            
        res = supabase.table("costo_materiali").select("*").gte("data", str(data_inizio_report)).lte("data", str(data_fine_report)).execute()
        for r in res.data:
            if filtro_cantiere != "Tutti i cantieri" and str(r['cantiere_id']) != filtro_cantiere.split(" - ")[0]: continue
            if filtro_descrizione and filtro_descrizione.lower() not in r['fornitore'].lower(): continue
            costi_list.append({"Tipo": "Materiale", "Data": r['data'], "Cantiere": r['cantiere_id'], "Descrizione": r['fornitore'], "Importo": r['imponibile']})
    except Exception as e:
        st.error(f"Errore caricamento costi: {e}")

    # Gestione Costi Amministrativi (Ripartiti se c'è un singolo cantiere)
    if filtro_cantiere == "Tutti i cantieri":
        try:
            res = supabase.table("costo_amministrativo").select("*").gte("data", str(data_inizio_report)).lte("data", str(data_fine_report)).execute()
            for r in res.data:
                if filtro_descrizione and filtro_descrizione.lower() not in r['descrizione'].lower(): continue
                costi_list.append({"Tipo": "Amministrativo", "Data": r['data'], "Cantiere": "Generale", "Descrizione": r['descrizione'], "Importo": r['importo']})
        except Exception as e:
            pass
    else:
        cid_selezionato = int(filtro_cantiere.split(" - ")[0])
        try:
            ripartizione = calcola_quote_amministrative(str(data_inizio_report), str(data_fine_report), includi_esterne=True)
            quota_amm_cantiere = ripartizione['quote'].get(cid_selezionato, 0.0)
            
            if quota_amm_cantiere > 0:
                costi_list.append({
                    "Tipo": "Amm. Ripartito", 
                    "Data": str(data_fine_report), 
                    "Cantiere": filtro_cantiere.split(" - ")[1], 
                    "Descrizione": "Quota costi amministrativi (calcolata su ore lavorate)", 
                    "Importo": quota_amm_cantiere
                })
        except Exception as e:
            st.error(f"Errore calcolo costi amministrativi: {e}")

    if not costi_list:
        st.info("Nessun costo trovato con i filtri selezionati.")
    else:
        df_report = pd.DataFrame(costi_list)
        cant_map = {r['id']: r['indirizzo'] for r in df_cantieri.to_dict('records')} if not df_cantieri.empty else {}
        df_report['Cantiere'] = df_report['Cantiere'].apply(lambda x: cant_map.get(x, x) if isinstance(x, int) else x)
        df_report['Data_Obj'] = pd.to_datetime(df_report['Data'])
        df_report = df_report.sort_values(by='Data_Obj', ascending=False)
        
        totale_importo = df_report['Importo'].sum()
        df_visual = df_report[['Tipo', 'Data', 'Cantiere', 'Descrizione', 'Importo']].copy()
        df_visual['Data'] = df_visual['Data'].apply(formatta_data_italiana)
        df_visual['Importo'] = df_visual['Importo'].apply(lambda x: f"€ {x:,.2f}")
        
        riga_totale = pd.DataFrame([{'Tipo': '', 'Data': '', 'Cantiere': '', 'Descrizione': 'TOTALE', 'Importo': f"€ {totale_importo:,.2f}"}])
        st.dataframe(pd.concat([df_visual, riga_totale], ignore_index=True), use_container_width=True)
        
        if st.button("📄 Esporta Report in PDF", type="primary", key="btn_export_report_dettagliato"):
            try:
                filename = f"Report_Costi_{datetime.date.today()}.pdf"
                doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                elements = []
                styles = getSampleStyleSheet()
                style_cell = ParagraphStyle('cell_style', parent=styles['Normal'], fontSize=8, leading=10, alignment=0)
                
                elements.append(Paragraph(f"Report Costi dal {formatta_data_italiana(data_inizio_report)} al {formatta_data_italiana(data_fine_report)}", styles['Title']))
                elements.append(Paragraph(f"Filtro: Cantiere: {filtro_cantiere} | Ricerca: {filtro_descrizione}", styles['Normal']))
                elements.append(Spacer(1, 12))
                
                data_rows = [["Tipo", "Data", "Cantiere", "Descrizione", "Importo (€)"]]
                for _, r in df_report.iterrows():
                    data_rows.append([r['Tipo'], formatta_data_italiana(r['Data']), Paragraph(str(r['Cantiere']), style_cell), Paragraph(str(r['Descrizione']), style_cell), f"{r['Importo']:,.2f}"])
                data_rows.append(["", "", "", "TOTALE GENERALE", f"{totale_importo:,.2f}"])
                
                t = Table(data_rows, colWidths=[80, 70, 180, 200, 80], repeatRows=1)
                t.setStyle(TableStyle([
                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#2C3E50")),
                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                    ('BACKGROUND', (0, 1), (-1, -2), colors.HexColor("#F4F6F7")),
                    ('GRID', (0, 0), (-1, -1), 1, colors.HexColor("#BDC3C7")),
                    ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
                ]))
                elements.append(t)
                doc.build(elements)
                st.success(f"PDF generato: {filename}")
                with open(filename, "rb") as f: st.download_button("⬇️ Scarica il PDF", data=f, file_name=filename, mime="application/pdf")
            except Exception as e: st.error(f"Errore PDF: {e}")

    st.divider()

    # --- SEZIONE 4: GRAFICO ANDAMENTO ---
    st.subheader("📈 Andamento Economico")
    try:
        res_inc = supabase.table("incassi").select("data, imponibile").execute()
        res_man = supabase.table("costo_manodopera").select("data, totale").execute()
        res_mat = supabase.table("costo_materiali").select("data, imponibile").execute()
        res_amm = supabase.table("costo_amministrativo").select("data, importo").execute()
        
        all_movs = []
        if res_inc.data: all_movs.extend([{'data': r['data'], 'totale': r['imponibile'], 'Tipo': 'Incasso'} for r in res_inc.data])
        if res_man.data: all_movs.extend([{'data': r['data'], 'totale': r['totale'], 'Tipo': 'Costo'} for r in res_man.data])
        if res_mat.data: all_movs.extend([{'data': r['data'], 'totale': r['imponibile'], 'Tipo': 'Costo'} for r in res_mat.data])
        if res_amm.data: all_movs.extend([{'data': r['data'], 'totale': r['importo'], 'Tipo': 'Costo'} for r in res_amm.data])
        
        if not all_movs:
            st.info("Nessun dato disponibile per il grafico.")
        else:
            df_mov = pd.DataFrame(all_movs)
            df_mov['data'] = pd.to_datetime(df_mov['data'])
            df_mov = df_mov.sort_values('data')
            df_mov['Incassi Cum'] = df_mov.apply(lambda x: x['totale'] if x['Tipo'] == 'Incasso' else 0, axis=1).cumsum()
            df_mov['Costi Cum'] = df_mov.apply(lambda x: x['totale'] if x['Tipo'] == 'Costo' else 0, axis=1).cumsum()
            
            fig, ax = plt.subplots(figsize=(10, 4))
            ax.plot(df_mov['data'], df_mov['Incassi Cum'], label='Incassi', color='green', marker='o', linewidth=2)
            ax.plot(df_mov['data'], df_mov['Costi Cum'], label='Costi', color='red', marker='x', linewidth=2)
            ax.legend(); ax.grid(True, linestyle='--', alpha=0.6)
            ax.xaxis.set_major_formatter(mdates.DateFormatter('%d/%m/%Y'))
            plt.xticks(rotation=45); plt.tight_layout()
            st.pyplot(fig)
    except Exception as e: st.error(f"Errore nel grafico: {e}")

def page_stampe():
    torna_alla_home()
    st.title("🖨️ Stampe e Report Personalizzati")
    
    tab1, tab2, tab3, tab4 = st.tabs(["📄 Costi per Cantiere", "👷 Costi per Operaio", "💸 Pagamenti", "⚖️ Liquidità Cantiere"])
    
    try:
        df_cantieri = get_cantieri()
    except:
        df_cantieri = pd.DataFrame()

    opzioni_cantieri = [("Tutti", 0)] + [(row['indirizzo'], row['id']) for _, row in df_cantieri.iterrows()] if not df_cantieri.empty else [("Tutti", 0)]
    cant_map = {r['id']: r['indirizzo'] for r in df_cantieri.to_dict('records')} if not df_cantieri.empty else {}
    
    # --- TAB 1: REPORT PER CANTIERE ---
    with tab1:
        st.subheader("Genera Report Costi per Cantiere")
        with st.container():
            col_s1, col_s2 = st.columns(2)
            s_data_ini = col_s1.date_input("Periodo Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="st_data_ini")
            s_data_fin = col_s2.date_input("Periodo Al", value=datetime.date.today(), format="DD/MM/YYYY", key="st_data_fin")
            col_s3, col_s4 = st.columns(2)
            s_cantiere = col_s3.selectbox("Cantiere", opzioni_cantieri, format_func=lambda x: x[0], key="st_cantiere")
            try:
                res_cat = supabase.table("categorie_amministrative").select("nome").execute()
                lista_categorie = [c['nome'] for c in res_cat.data]
            except: lista_categorie = []
            opzioni_tipologia = ["Tutti", "Solo Operai", "Solo Materiale", "Operai + Materiali", "Operai + Materiali + Tutte le Categorie Amm."] + [f"Solo {cat}" for cat in lista_categorie]
            s_tipo = col_s4.selectbox("Tipologia Costo", opzioni_tipologia, key="st_tipo")
            
            if st.button("🖨️ Genera PDF Cantiere", type="primary"):
                try:
                    report_data = []
                    tot_report = 0.0
                    res_man = supabase.table("costo_manodopera").select("*").gte("data", str(s_data_ini)).lte("data", str(s_data_fin)).execute()
                    res_mat = supabase.table("costo_materiali").select("*").gte("data", str(s_data_ini)).lte("data", str(s_data_fin)).execute()
                    res_amm = supabase.table("costo_amministrativo").select("*").gte("data", str(s_data_ini)).lte("data", str(s_data_fin)).execute()
                    
                    quota_amm_cantiere = 0.0
                    if s_cantiere[1] != 0:
                        ripartizione = calcola_quote_amministrative(str(s_data_ini), str(s_data_fin), includi_esterne=True)
                        quota_amm_cantiere = ripartizione['quote'].get(s_cantiere[1], 0.0)

                    if "Operai" in s_tipo or s_tipo == "Tutti":
                        for r in res_man.data:
                            if s_cantiere[1] != 0 and str(r['cantiere_id']) != str(s_cantiere[1]): continue
                            tot_report += float(r['totale'])
                            report_data.append({"Tipo": "Operai", "Data": r['data'], "Cantiere": cant_map.get(r['cantiere_id'], r['cantiere_id']), "Descrizione": f"{r['operaio']} - {r['descrizione']}", "Importo": r['totale']})

                    if "Material" in s_tipo or s_tipo == "Tutti":
                        for r in res_mat.data:
                            if s_cantiere[1] != 0 and str(r['cantiere_id']) != str(s_cantiere[1]): continue
                            tot_report += float(r['imponibile'])
                            report_data.append({"Tipo": "Materiale", "Data": r['data'], "Cantiere": cant_map.get(r['cantiere_id'], r['cantiere_id']), "Descrizione": r['fornitore'], "Importo": r['imponibile']})

                    cat_da_cercare = []
                    if s_tipo == "Operai + Materiali + Tutte le Categorie Amm." or s_tipo == "Tutti": cat_da_cercare = lista_categorie
                    elif s_tipo.startswith("Solo ") and s_tipo not in ["Solo Operai", "Solo Materiale"]: cat_da_cercare = [s_tipo.replace("Solo ", "")]

                    if cat_da_cercare:
                        for r in res_amm.data:
                            if r['descrizione'] in cat_da_cercare:
                                if s_cantiere[1] != 0:
                                    tot_costi_amm = sum(float(x['importo']) for x in res_amm.data)
                                    if tot_costi_amm > 0 and quota_amm_cantiere > 0:
                                        proporzione_costo = float(r['importo']) / tot_costi_amm
                                        importo_ripartito = proporzione_costo * quota_amm_cantiere
                                        tot_report += importo_ripartito
                                        report_data.append({"Tipo": r['descrizione'], "Data": r['data'], "Cantiere": s_cantiere[0], "Descrizione": r['descrizione'], "Importo": importo_ripartito})
                                else:
                                    tot_report += float(r['importo'])
                                    report_data.append({"Tipo": r['descrizione'], "Data": r['data'], "Cantiere": "Generale", "Descrizione": r['descrizione'], "Importo": r['importo']})
                    
                    if not report_data: st.warning("Nessun dato trovato.")
                    else:
                        df_rep = pd.DataFrame(report_data).sort_values("Data")
                        filename = f"Report_Cantiere_{datetime.date.today()}.pdf"
                        doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                        elements = []
                        styles = getSampleStyleSheet()
                        style_cell = ParagraphStyle('cell_style', parent=styles['Normal'], fontSize=7, leading=9, alignment=0)
                        style_num = ParagraphStyle('num_style', parent=styles['Normal'], fontSize=7, leading=9, alignment=2)
                        
                        def intestazione_pagina(canvas, doc):
                            canvas.saveState()
                            canvas.setFont('Helvetica', 8)
                            canvas.setFillColor(colors.grey)
                            canvas.drawString(30, 20, f"Cantiere: {s_cantiere[0]} | Tipologia: {s_tipo} | Pagina {doc.page}")
                            canvas.restoreState()

                        data_rows = [["Tipo", "Data", "Cantiere", "Descrizione", "Importo (€)"]]
                        for _, r in df_rep.iterrows():
                            data_rows.append([Paragraph(str(r['Tipo']), style_cell), formatta_data_italiana(r['Data']), Paragraph(str(r['Cantiere']), style_cell), Paragraph(str(r['Descrizione']), style_cell), Paragraph(f"{r['Importo']:,.2f}", style_num)])
                        data_rows.append(["", "", "", "TOTALE GENERALE", f"{tot_report:,.2f}"])
                        
                        t = Table(data_rows, colWidths=[90, 60, 140, 230, 80], repeatRows=1)
                        t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#2C3E50")), ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke), ('ALIGN', (0, 0), (-1, -1), 'CENTER'), ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'), ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7"))]))
                        elements.append(t)
                        
                        elements.append(PageBreak())
                        elements.append(Paragraph("<b>Riepilogo Costi per Categoria</b>", styles['Heading2']))
                        elements.append(Spacer(1, 12))
                        
                        def somma_se_contiene(df, parole):
                            mask = df['Tipo'].apply(lambda x: any(p in x.lower().replace('.', '') for p in parole))
                            return df[mask]['Importo'].sum()

                        tot_operai = df_rep[df_rep['Tipo'] == 'Operai']['Importo'].sum()
                        tot_materiali = df_rep[df_rep['Tipo'] == 'Materiale']['Importo'].sum()
                        tot_inps = somma_se_contiene(df_rep, ['inps'])
                        tot_inail = somma_se_contiene(df_rep, ['inail'])
                        tot_cassa = somma_se_contiene(df_rep, ['cassa'])
                        tot_tutti_amm = df_rep[~df_rep['Tipo'].isin(['Operai', 'Materiale'])]['Importo'].sum()
                        tot_altri_amm = tot_tutti_amm - (tot_inps + tot_inail + tot_cassa)

                        matrix_data = [["", Paragraph("<b>Costi Manodopera<br/>Diretti</b>", style_cell), Paragraph("<b>Costi Manodopera<br/>Indiretti</b>", style_cell), Paragraph("<b>Materiali</b>", style_cell), Paragraph("<b>Altri Amministrativi</b>", style_cell)]]
                        matrix_data.append(["Operai", f"€ {tot_operai:,.2f}", "", "", ""])
                        matrix_data.append(["INPS", "", f"€ {tot_inps:,.2f}", "", ""])
                        matrix_data.append(["INAIL", "", f"€ {tot_inail:,.2f}", "", ""])
                        matrix_data.append(["Cassa Edile", "", f"€ {tot_cassa:,.2f}", "", ""])
                        matrix_data.append(["Materiali", "", "", f"€ {tot_materiali:,.2f}", ""])
                        
                        categorie_rimanenti = [c for c in lista_categorie if not any(p in c.lower().replace('.', '') for p in ['inps', 'inail', 'cassa'])]
                        for cat in categorie_rimanenti:
                            val_cat = somma_se_contiene(df_rep, [cat.lower().replace('.', '')])
                            if val_cat > 0: matrix_data.append([cat, "", "", "", f"€ {val_cat:,.2f}"])
                        
                        matrix_data.append(["Totali", f"€ {tot_operai:,.2f}", f"€ {tot_inps + tot_inail + tot_cassa:,.2f}", f"€ {tot_materiali:,.2f}", f"€ {tot_altri_amm:,.2f}"])
                        matrix_data.append(["Totale Generale", f"€ {tot_report:,.2f}", "", "", ""])

                        t_matrix = Table(matrix_data, colWidths=[120, 130, 130, 90, 110])
                        style_matrix = [('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#BDC3C7")), ('ALIGN', (0, 0), (-1, -1), 'CENTER'), ('ALIGN', (0, 1), (0, -1), 'LEFT'), ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'), ('FONTNAME', (0, -2), (-1, -1), 'Helvetica-Bold'), ('BACKGROUND', (0, -2), (-1, -2), colors.HexColor("#ECF0F1")), ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#F4F6F7")), ('GRID', (0, 0), (-1, -1), 1, colors.black), ('TOPPADDING', (0, 0), (-1, -1), 6), ('BOTTOMPADDING', (0, 0), (-1, -1), 6)]
                        for i in range(1, len(matrix_data)): style_matrix.append(('BACKGROUND', (0, i), (0, i), colors.HexColor("#E8F4F8")))
                        t_matrix.setStyle(TableStyle(style_matrix))
                        elements.append(t_matrix)
                        
                        doc.build(elements, onFirstPage=intestazione_pagina, onLaterPages=intestazione_pagina)
                        st.success(f"PDF generato con successo!")
                        with open(filename, "rb") as f: st.download_button("⬇️ Scarica il PDF Cantiere", data=f, file_name=filename, mime="application/pdf", key="dl_pdf_cantiere")
                except Exception as e: st.error(f"Errore: {e}")

       # --- TAB 2: REPORT COSTI PER OPERAIO (CON PAGAMENTI E SALDO) ---
    with tab2:
        st.subheader("Genera Report Costi per Operaio")
        st.write("Questo report mostra il dettaglio delle ore, dei costi, dei pagamenti e del saldo per ogni singolo operaio.")
        
        with st.container():
            col_o1, col_o2 = st.columns(2)
            o_data_ini = col_o1.date_input("Periodo Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="o_data_ini")
            o_data_fin = col_o2.date_input("Periodo Al", value=datetime.date.today(), format="DD/MM/YYYY", key="o_data_fin")
            
            # NUOVO MENU A TENDINA PER L'OPERAIO
            try:
                df_op_list = get_operai()
                opzioni_operai = ["Tutti gli operai"] + df_op_list['nome'].tolist()
            except:
                opzioni_operai = ["Tutti gli operai"]
            
            o_filtro_operaio = st.selectbox("Seleziona Operaio", opzioni_operai, key="o_filtro_operaio")
            
            if st.button("👷 Genera PDF per Operaio", type="primary"):
                try:
                    # Filtriamo i costi
                    query_man = supabase.table("costo_manodopera").select("*").gte("data", str(o_data_ini)).lte("data", str(o_data_fin))
                    if o_filtro_operaio != "Tutti gli operai":
                        query_man = query_man.eq("operaio", o_filtro_operaio)
                    res_man = query_man.execute()
                    
                    # Filtriamo i pagamenti
                    query_pag = supabase.table("pagamenti").select("*").eq("tipo", "Operaio").gte("data", str(o_data_ini)).lte("data", str(o_data_fin))
                    if o_filtro_operaio != "Tutti gli operai":
                        query_pag = query_pag.eq("riferimento", o_filtro_operaio)
                    res_pag = query_pag.execute()
                    
                    df_man = pd.DataFrame(res_man.data)
                    df_pag = pd.DataFrame(res_pag.data)

                    if df_man.empty and df_pag.empty:
                        st.warning("Nessun costo o pagamento operaio trovato nel periodo selezionato.")
                    else:
                        # Prepariamo il DataFrame dei costi
                        if not df_man.empty:
                            df_man['cantiere_id'] = df_man['cantiere_id'].apply(lambda x: int(x) if pd.notnull(x) else 0)
                            df_man['CantiereNome'] = df_man['cantiere_id'].apply(lambda x: cant_map.get(x, "Generale") if x != 0 else "Generale")
                            df_raggruppato = df_man.groupby(['operaio', 'cantiere_id', 'CantiereNome']).agg(
                                Ore_Totali=('ore', 'sum'),
                                Costo_Totale=('totale', 'sum')
                            ).reset_index()
                        else:
                            df_raggruppato = pd.DataFrame(columns=['operaio', 'cantiere_id', 'CantiereNome', 'Ore_Totali', 'Costo_Totale'])

                        # Prepariamo il dizionario dei pagamenti (chiave: operaio + cantiere_id)
                        pag_dict = {}
                        if not df_pag.empty:
                            df_pag['cantiere_id'] = df_pag['cantiere_id'].apply(lambda x: int(x) if pd.notnull(x) else 0)
                            for _, r in df_pag.iterrows():
                                key = (r['riferimento'], r['cantiere_id'])
                                pag_dict[key] = pag_dict.get(key, 0.0) + float(r['importo'])

                        # Se ci sono pagamenti senza costi corrispondenti, aggiungiamo le righe mancanti
                        existing = set(zip(df_raggruppato['operaio'], df_raggruppato['cantiere_id']))
                        for (op, cid), pagato in pag_dict.items():
                            if (op, cid) not in existing:
                                nome_cant = cant_map.get(cid, "Generale") if cid != 0 else "Generale"
                                df_raggruppato = pd.concat([df_raggruppato, pd.DataFrame([{'operaio': op, 'cantiere_id': cid, 'CantiereNome': nome_cant, 'Ore_Totali': 0.0, 'Costo_Totale': 0.0}])], ignore_index=True)

                        df_raggruppato = df_raggruppato.sort_values(by=['operaio', 'CantiereNome'])
                        
                        filename = f"Riepilogo_Operai_{datetime.date.today()}.pdf"
                        doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                        elements = []
                        styles = getSampleStyleSheet()
                        style_cell = ParagraphStyle('cell_style', parent=styles['Normal'], fontSize=7, leading=9, alignment=0)
                        style_num = ParagraphStyle('num_style', parent=styles['Normal'], fontSize=7, leading=9, alignment=2)
                        
                        def intestazione_pagina_operaio(canvas, doc):
                            canvas.saveState()
                            canvas.setFont('Helvetica', 8)
                            canvas.setFillColor(colors.grey)
                            canvas.drawString(30, 20, f"Riepilogo Costi e Pagamenti Operai dal {formatta_data_italiana(o_data_ini)} al {formatta_data_italiana(o_data_fin)} | {o_filtro_operaio} | Pagina {doc.page}")
                            canvas.restoreState()

                        elements.append(Paragraph(f"Riepilogo Costi e Pagamenti per Operaio", styles['Title']))
                        elements.append(Paragraph(f"<b>Filtro:</b> {o_filtro_operaio}", styles['Normal']))
                        elements.append(Spacer(1, 12))
                        
                        data_rows = [["Operaio", "Cantiere", "Ore", "Costo (€)", "Pagato (€)", "Saldo (€)"]]
                        grand_total_ore, grand_total_costo, grand_total_pagato, grand_total_saldo = 0.0, 0.0, 0.0, 0.0
                        operaio_corrente, subtotale_ore, subtotale_costo, subtotale_pagato, subtotale_saldo = None, 0.0, 0.0, 0.0, 0.0
                        
                        for _, r in df_raggruppato.iterrows():
                            cid = r['cantiere_id']
                            pagato = pag_dict.get((r['operaio'], cid), 0.0)
                            saldo = float(r['Costo_Totale']) - pagato

                            if operaio_corrente is not None and r['operaio'] != operaio_corrente:
                                data_rows.append([f"TOTALE {operaio_corrente.upper()}", "", f"{subtotale_ore:.1f}", f"{subtotale_costo:,.2f}", f"{subtotale_pagato:,.2f}", f"{subtotale_saldo:,.2f}"])
                                data_rows.append(["", "", "", "", "", ""])
                                subtotale_ore, subtotale_costo, subtotale_pagato, subtotale_saldo = 0.0, 0.0, 0.0, 0.0
                            
                            if r['operaio'] != operaio_corrente:
                                operaio_corrente = r['operaio']
                            
                            subtotale_ore += float(r['Ore_Totali'])
                            subtotale_costo += float(r['Costo_Totale'])
                            subtotale_pagato += pagato
                            subtotale_saldo += saldo
                            
                            grand_total_ore += float(r['Ore_Totali'])
                            grand_total_costo += float(r['Costo_Totale'])
                            grand_total_pagato += pagato
                            grand_total_saldo += saldo
                            
                            data_rows.append([
                                Paragraph(str(r['operaio']), style_cell),
                                Paragraph(str(r['CantiereNome']), style_cell),
                                Paragraph(f"{r['Ore_Totali']:,.1f}", style_num),
                                Paragraph(f"{r['Costo_Totale']:,.2f}", style_num),
                                Paragraph(f"{pagato:,.2f}", style_num),
                                Paragraph(f"{saldo:,.2f}", style_num)
                            ])
                        
                        if operaio_corrente is not None:
                            data_rows.append([f"TOTALE {operaio_corrente.upper()}", "", f"{subtotale_ore:.1f}", f"{subtotale_costo:,.2f}", f"{subtotale_pagato:,.2f}", f"{subtotale_saldo:,.2f}"])
                            data_rows.append(["", "", "", "", "", ""])
                        
                        # Se stiamo stampando un solo operaio, evitiamo di stampare un "TOTALE GENERALE ASSOLUTO" ridondante
                        if o_filtro_operaio == "Tutti gli operai":
                            data_rows.append(["TOTALE GENERALE ASSOLUTO", "", f"{grand_total_ore:.1f}", f"{grand_total_costo:,.2f}", f"{grand_total_pagato:,.2f}", f"{grand_total_saldo:,.2f}"])
                        
                        t = Table(data_rows, colWidths=[200, 170, 50, 80, 80, 80], repeatRows=1)
                        style_cmds = [
                            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#2C3E50")),
                            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                            ('FONTSIZE', (0, 0), (-1, 0), 8),
                            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7")),
                        ]
                        for i, row in enumerate(data_rows):
                            if str(row[0]).startswith("TOTALE") and row[0] != "TOTALE GENERALE ASSOLUTO":
                                style_cmds.append(('BACKGROUND', (0, i), (-1, i), colors.HexColor("#EAECEE")))
                                style_cmds.append(('FONTNAME', (0, i), (-1, i), 'Helvetica-Bold'))
                            elif row[0] == "TOTALE GENERALE ASSOLUTO":
                                style_cmds.append(('BACKGROUND', (0, i), (-1, i), colors.HexColor("#D5F4E6")))
                                style_cmds.append(('FONTNAME', (0, i), (-1, i), 'Helvetica-Bold'))

                        t.setStyle(TableStyle(style_cmds))
                        elements.append(t)
                        
                        doc.build(elements, onFirstPage=intestazione_pagina_operaio, onLaterPages=intestazione_pagina_operaio)
                        st.success(f"PDF generato con successo!")
                        with open(filename, "rb") as f: st.download_button("⬇️ Scarica il PDF Operai", data=f, file_name=filename, mime="application/pdf", key="dl_pdf_operai")

                except Exception as e:
                    st.error(f"Errore generazione report operai: {e}")

    # --- TAB 3: RIEPILOGO PAGAMENTI ---
    with tab3:
        st.subheader("Genera Report Pagamenti")
        with st.container():
            col_p1, col_p2 = st.columns(2)
            p_data_ini = col_p1.date_input("Periodo Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="p_st_data_ini")
            p_data_fin = col_p2.date_input("Periodo Al", value=datetime.date.today(), format="DD/MM/YYYY", key="p_st_data_fin")
            col_p3, col_p4 = st.columns(2)
            p_tipo = col_p3.selectbox("Categoria Pagamento", ["Tutti", "Operai", "Fornitori", "Amministrativi"], key="p_st_tipo")
            
            filtro_specifico = "Tutti"; cantiere_filtro = 0
            if p_tipo == "Operai":
                try: lista_op = ["Tutti gli operai"] + get_operai()['nome'].tolist()
                except: lista_op = ["Tutti gli operai"]
                filtro_specifico = col_p4.selectbox("Seleziona Operaio", lista_op, key="p_st_sel_op")
            elif p_tipo == "Fornitori":
                try: lista_forn = ["Tutti i fornitori"] + get_fornitori()['nome'].tolist()
                except: lista_forn = ["Tutti i fornitori"]
                filtro_specifico = col_p4.selectbox("Seleziona Fornitore", lista_forn, key="p_st_sel_forn")
                cantiere_filtro_nome = st.selectbox("Filtra per Cantiere", opzioni_cantieri, format_func=lambda x: x[0], key="p_st_cant_forn")
                cantiere_filtro = cantiere_filtro_nome[1]
            elif p_tipo == "Amministrativi":
                try: lista_cat = ["Tutte le categorie"] + [c['nome'] for c in supabase.table("categorie_amministrative").select("nome").execute().data]
                except: lista_cat = ["Tutte le categorie"]
                filtro_specifico = col_p4.selectbox("Seleziona Categoria", lista_cat, key="p_st_sel_cat")

            if st.button("💸 Genera PDF Pagamenti", type="primary"):
                try:
                    tipo_db = "Tutti"
                    if p_tipo == "Operai": tipo_db = "Operaio"
                    elif p_tipo == "Fornitori": tipo_db = "Fornitore"
                    elif p_tipo == "Amministrativi": tipo_db = "Amministrativo"
                    
                    query = supabase.table("pagamenti").select("*").gte("data", str(p_data_ini)).lte("data", str(p_data_fin))
                    if tipo_db != "Tutti": query = query.eq("tipo", tipo_db)
                    if cantiere_filtro != 0: query = query.eq("cantiere_id", cantiere_filtro)
                    
                    res = query.execute()
                    df_pag = pd.DataFrame(res.data)
                    if not df_pag.empty and filtro_specifico not in ["Tutti", "Tutti gli operai", "Tutti i fornitori", "Tutte le categorie"]:
                        df_pag = df_pag[df_pag['riferimento'] == filtro_specifico]
                    
                    if df_pag.empty: st.warning("Nessun pagamento trovato.")
                    else:
                        df_pag = df_pag.sort_values("data")
                        filename = f"Report_Pagamenti_{datetime.date.today()}.pdf"
                        doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                        elements = []
                        styles = getSampleStyleSheet()
                        style_cell = ParagraphStyle('cell_style', parent=styles['Normal'], fontSize=8, leading=10, alignment=0)
                        
                        def intestazione_pagina_pagamenti(canvas, doc):
                            canvas.saveState()
                            canvas.setFont('Helvetica', 8)
                            canvas.setFillColor(colors.grey)
                            canvas.drawString(30, 20, f"Report Pagamenti dal {formatta_data_italiana(p_data_ini)} al {formatta_data_italiana(p_data_fin)} | Filtro: {p_tipo} - {filtro_specifico} | Pagina {doc.page}")
                            canvas.restoreState()

                        elements.append(Paragraph(f"Report Pagamenti: {p_tipo} - {filtro_specifico}", styles['Title']))
                        elements.append(Spacer(1, 12))
                        
                        data_rows = [["Data", "Tipo", "Destinatario", "Descrizione", "Importo (€)"]]
                        for _, r in df_pag.iterrows():
                            data_rows.append([formatta_data_italiana(r['data']), Paragraph(str(r['tipo']), style_cell), Paragraph(str(r['riferimento']), style_cell), Paragraph(str(r['descrizione'] or ""), style_cell), f"{r['importo']:,.2f}"])
                        data_rows.append(["", "", "", "TOTALE GENERALE", f"{df_pag['importo'].sum():,.2f}"])
                        
                        t = Table(data_rows, colWidths=[70, 80, 150, 250, 80], repeatRows=1)
                        t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#2C3E50")), ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke), ('ALIGN', (0, 0), (-1, -1), 'CENTER'), ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'), ('BACKGROUND', (0, 1), (-1, -2), colors.HexColor("#F4F6F7")), ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7")), ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold')]))
                        elements.append(t)
                        doc.build(elements, onFirstPage=intestazione_pagina_pagamenti, onLaterPages=intestazione_pagina_pagamenti)
                        st.success(f"PDF generato!")
                        with open(filename, "rb") as f: st.download_button("⬇️ Scarica il PDF Pagamenti", data=f, file_name=filename, mime="application/pdf", key="dl_pdf_pagamenti")
                except Exception as e: st.error(f"Errore: {e}")

    # --- TAB 4: LIQUIDITA' CANTIERE ---
    with tab4:
        st.subheader("Riepilogo Liquidità per Cantiere")
        st.write("Confronta i costi totali del cantiere con i pagamenti già effettuati per calcolare il saldo.")
        
        with st.container():
            col_l1, col_l2 = st.columns(2)
            l_data_ini = col_l1.date_input("Periodo Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="l_data_ini")
            l_data_fin = col_l2.date_input("Periodo Al", value=datetime.date.today(), format="DD/MM/YYYY", key="l_data_fin")
            
            l_cantiere_nome = st.selectbox("Seleziona Cantiere", opzioni_cantieri[1:], format_func=lambda x: x[0], key="l_cantiere_sel") 
            
            if st.button("⚖️ Genera PDF Liquidità", type="primary"):
                if l_cantiere_nome is None: st.warning("Seleziona un cantiere.")
                else:
                    cid = l_cantiere_nome[1]
                    
                    res_man = supabase.table("costo_manodopera").select("totale").eq("cantiere_id", cid).gte("data", str(l_data_ini)).lte("data", str(l_data_fin)).execute()
                    tot_man = sum(float(r['totale']) for r in res_man.data) if res_man.data else 0.0
                    
                    res_mat = supabase.table("costo_materiali").select("totale").eq("cantiere_id", cid).gte("data", str(l_data_ini)).lte("data", str(l_data_fin)).execute()
                    tot_mat = sum(float(r['totale']) for r in res_mat.data) if res_mat.data else 0.0
                    
                    ripartizione = calcola_quote_amministrative(str(l_data_ini), str(l_data_fin), includi_esterne=True)
                    quota_amm = ripartizione['quote'].get(cid, 0.0)
                    
                    tot_costi = tot_man + tot_mat + quota_amm
                    
                    res_pag = supabase.table("pagamenti").select("importo, tipo").eq("cantiere_id", cid).gte("data", str(l_data_ini)).lte("data", str(l_data_fin)).execute()
                    df_pag = pd.DataFrame(res_pag.data)
                    
                    tot_pag_man = df_pag[df_pag['tipo'] == 'Operaio']['importo'].sum() if not df_pag.empty else 0.0
                    tot_pag_mat = df_pag[df_pag['tipo'] == 'Fornitore']['importo'].sum() if not df_pag.empty else 0.0
                    tot_pag_amm = df_pag[df_pag['tipo'] == 'Amministrativo']['importo'].sum() if not df_pag.empty else 0.0
                    tot_pag = df_pag['importo'].sum() if not df_pag.empty else 0.0
                        
                    saldo = tot_costi - tot_pag
                    
                    filename = f"Liquidita_Cantiere_{datetime.date.today()}.pdf"
                    doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                    elements = []
                    styles = getSampleStyleSheet()
                    style_cell = ParagraphStyle('cell_style', parent=styles['Normal'], fontSize=9, leading=12, alignment=0)
                    style_num = ParagraphStyle('num_style', parent=styles['Normal'], fontSize=9, leading=12, alignment=2)
                    
                    def intestazione_pagina_liq(canvas, doc):
                        canvas.saveState()
                        canvas.setFont('Helvetica', 8)
                        canvas.setFillColor(colors.grey)
                        canvas.drawString(30, 20, f"Liquidità Cantiere: {l_cantiere_nome[0]} | Dal {formatta_data_italiana(l_data_ini)} al {formatta_data_italiana(l_data_fin)} | Pagina {doc.page}")
                        canvas.restoreState()

                    elements.append(Paragraph(f"Riepilogo Liquidità Cantiere: {l_cantiere_nome[0]}", styles['Title']))
                    elements.append(Spacer(1, 12))
                    
                    elements.append(Paragraph("<b>1. Costi Accertati nel Periodo</b>", styles['Heading3']))
                    costi_rows = [
                        ["Costo Manodopera", f"€ {tot_man:,.2f}"],
                        ["Costo Materiali", f"€ {tot_mat:,.2f}"],
                        ["Quota Costi Amministrativi", f"€ {quota_amm:,.2f}"],
                        ["TOTALE COSTI", f"€ {tot_costi:,.2f}"]
                    ]
                    t_costi = Table(costi_rows, colWidths=[220, 100])
                    t_costi.setStyle(TableStyle([
                        ('ALIGN', (0, 0), (-1, -1), 'LEFT'), ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
                        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'), ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#ECF0F1")),
                        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7")),
                    ]))
                    elements.append(t_costi)
                    elements.append(Spacer(1, 20))
                    
                    elements.append(Paragraph("<b>2. Pagamenti Effettuati nel Periodo (su questo cantiere)</b>", styles['Heading3']))
                    pag_rows = [
                        ["Pagamenti a Operai", f"€ {tot_pag_man:,.2f}"],
                        ["Pagamenti a Fornitori", f"€ {tot_pag_mat:,.2f}"],
                        ["Pagamenti Amministrativi", f"€ {tot_pag_amm:,.2f}"],
                        ["TOTALE PAGATO", f"€ {tot_pag:,.2f}"]
                    ]
                    t_pag = Table(pag_rows, colWidths=[220, 100])
                    t_pag.setStyle(TableStyle([
                        ('ALIGN', (0, 0), (-1, -1), 'LEFT'), ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
                        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'), ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#ECF0F1")),
                        ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7")),
                    ]))
                    elements.append(t_pag)
                    elements.append(Spacer(1, 20))
                    
                    elements.append(Paragraph("<b>3. Situazione Finale</b>", styles['Heading3']))
                    saldo_color = colors.HexColor("#FADBD8") if saldo > 0 else colors.HexColor("#D5F4E6")
                    style_saldo_num = ParagraphStyle('saldo_num', parent=styles['Normal'], fontSize=12, leading=14, fontName='Helvetica-Bold', alignment=2)
                    style_saldo_txt = ParagraphStyle('saldo_txt', parent=styles['Normal'], fontSize=12, leading=14, fontName='Helvetica-Bold', alignment=0)
                    
                    saldo_rows = [[Paragraph("SALDO DA PAGARE (Costi - Pagamenti)", style_saldo_txt), Paragraph(f"€ {saldo:,.2f}", style_saldo_num)]]
                    t_saldo = Table(saldo_rows, colWidths=[200, 120])
                    t_saldo.setStyle(TableStyle([
                        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                        ('BACKGROUND', (0, 0), (-1, -1), saldo_color),
                        ('GRID', (0, 0), (-1, -1), 1, colors.black),
                        ('TOPPADDING', (0, 0), (-1, -1), 10), ('BOTTOMPADDING', (0, 0), (-1, -1), 10),
                    ]))
                    elements.append(t_saldo)
                    
                    doc.build(elements, onFirstPage=intestazione_pagina_liq, onLaterPages=intestazione_pagina_liq)
                    st.success(f"PDF generato con successo!")
                    
                    with open(filename, "rb") as f:
                        st.download_button("⬇️ Scarica il PDF Liquidità", data=f, file_name=filename, mime="application/pdf", key="dl_pdf_liq")


# --- NAVIGAZIONE ---
if not st.session_state.logged_in:
    login_page()
else:
    with st.sidebar:
        st.markdown(f"### 👤 Utente: {st.session_state.username}")
        st.divider()
        if st.button("🏠 Home", use_container_width=True, key="sidebar_home"): st.session_state.current_page = "Home"; st.rerun()
        if st.button("👥 Anagrafiche", use_container_width=True, key="sidebar_anagrafiche"): st.session_state.current_page = "Anagrafiche"; st.rerun()
        if st.button("📉 Costi", use_container_width=True, key="sidebar_costi"): st.session_state.current_page = "Costi"; st.rerun()
        if st.button("💰 Incassi", use_container_width=True, key="sidebar_incassi"): st.session_state.current_page = "Incassi"; st.rerun()
        if st.button("💸 Pagamenti", use_container_width=True, key="sidebar_pagamenti"): st.session_state.current_page = "Pagamenti"; st.rerun()
        if st.button("📈 Avanzamento", use_container_width=True, key="sidebar_avanzamento"): st.session_state.current_page = "Avanzamento"; st.rerun()
        if st.button("📊 Riepilogo", use_container_width=True, key="sidebar_riepilogo"): st.session_state.current_page = "Riepilogo"; st.rerun()
        if st.button("⚖️ Bilanci", use_container_width=True, key="sidebar_bilanci"): st.session_state.current_page = "Bilanci"; st.rerun()
        if st.button("🖨️ Stampe", use_container_width=True, key="sidebar_stampe"): st.session_state.current_page = "Stampe"; st.rerun()
        if st.session_state.is_admin:
            if st.button("👤 Gestione Utenti", use_container_width=True, key="sidebar_utenti"): st.session_state.current_page = "Utenti"; st.rerun()
        st.divider()
        if st.button("🚪 Logout", type="primary", use_container_width=True, key="sidebar_logout"):
            st.session_state.logged_in = False; st.session_state.is_admin = False; st.rerun()

    if st.session_state.current_page == "Home": page_home()
    elif st.session_state.current_page == "Anagrafiche": page_anagrafiche()
    elif st.session_state.current_page == "Costi": page_costi()
    elif st.session_state.current_page == "Incassi": page_incassi()
    elif st.session_state.current_page == "Pagamenti": page_pagamenti()
    elif st.session_state.current_page == "Avanzamento": page_avanzamento()
    elif st.session_state.current_page == "Riepilogo": page_riepilogo()
    elif st.session_state.current_page == "Bilanci": page_bilanci()
    elif st.session_state.current_page == "Stampe": page_stampe()
    elif st.session_state.current_page == "Utenti" and st.session_state.is_admin: page_utenti()
