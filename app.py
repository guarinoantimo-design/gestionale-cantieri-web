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

# Nuova libreria per Supabas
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

# --- FUNZIONE PER EXCEL ---
def scarica_excel(df, filename, key, sheet_name="Dati"):
    buffer = io.BytesIO()
    df.to_excel(buffer, index=False, sheet_name=sheet_name, engine='openpyxl')
    st.download_button(
        label="📊 Scarica Excel",
        data=buffer.getvalue(),
        file_name=filename,
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        key=key
    )

def genera_sottoconto(tipo_entita, nome_entita, data_ini, data_fin):
    """Genera il sottoconto (mastro) per un soggetto: tutti i costi e tutti i pagamenti."""
    movimenti = []
    
    if tipo_entita == "Fornitore":
        res_f = supabase.table("costo_materiali").select("*").eq("fornitore", nome_entita).gte("data", str(data_ini)).lte("data", str(data_fin)).execute()
        for r in res_f.data:
            movimenti.append({
                "Data": r['data'],
                "Descrizione": f"Fattura {r['documento'] or 'N/D'}",
                "Dettaglio": f"Imp. € {r['imponibile']:,.2f} + IVA {r['iva']:.0f}%",
                "Tipo": "Fattura",
                "Dare": float(r['totale']),
                "Avere": 0.0
            })
        tipo_pag = "Fornitore"
    elif tipo_entita == "Operaio":
        res_c = supabase.table("costo_manodopera").select("*").eq("operaio", nome_entita).gte("data", str(data_ini)).lte("data", str(data_fin)).execute()
        for r in res_c.data:
            movimenti.append({
                "Data": r['data'],
                "Descrizione": r['descrizione'] or "Lavoro in cantiere",
                "Dettaglio": f"{r['ore']} ore x € {r['costo_orario']:,.2f}",
                "Tipo": "Costo Personale",
                "Dare": float(r['totale']),
                "Avere": 0.0
            })
        tipo_pag = "Operaio"
    else:
        res_c = supabase.table("costo_amministrativo").select("*").eq("descrizione", nome_entita).gte("data", str(data_ini)).lte("data", str(data_fin)).execute()
        for r in res_c.data:
            movimenti.append({
                "Data": r['data'],
                "Descrizione": r['descrizione'],
                "Dettaglio": "",
                "Tipo": "Costo Amministrativo",
                "Dare": float(r['importo']),
                "Avere": 0.0
            })
        tipo_pag = "Amministrativo"
    
    # Tutti i pagamenti per questo soggetto (specifici o generici, ora equivalenti)
    res_p = supabase.table("pagamenti").select("*").eq("tipo", tipo_pag).eq("riferimento", nome_entita).gte("data", str(data_ini)).lte("data", str(data_fin)).execute()
    for r in res_p.data:
        movimenti.append({
            "Data": r['data'],
            "Descrizione": r['descrizione'] or "Pagamento",
            "Dettaglio": "",
            "Tipo": "Pagamento",
            "Dare": 0.0,
            "Avere": float(r['importo'])
        })
    
    if not movimenti:
        return pd.DataFrame()
    
    df = pd.DataFrame(movimenti)
    df['Data_Obj'] = pd.to_datetime(df['Data'])
    df = df.sort_values(['Data_Obj', 'Tipo']).reset_index(drop=True)
    df['Saldo'] = (df['Dare'] - df['Avere']).cumsum()
    df['Data_it'] = df['Data'].apply(formatta_data_italiana)
    
    return df

# --- FUNZIONE PULSANTE TORNA ALLA HOME ---
def torna_alla_home():
    if st.button("⬅️ Torna alla Home", key=f"home_btn_{st.session_state.get('current_page', '')}"):
        st.session_state.current_page = "Home"
        st.rerun()
    st.divider()

# --- AUTENTICAZIONE ---
def verify_login(username, password):
    try:
        response = supabase.table("users").select("password_hash, is_admin, is_viewer").eq("username", username).execute()
        if response.data:
            user = response.data[0]
            hashed_pw = hashlib.sha256(password.encode()).hexdigest()
            if user['password_hash'] == hashed_pw:
                return (username, user['is_admin'], user.get('is_viewer', False))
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
if 'is_viewer' not in st.session_state:
    st.session_state.is_viewer = False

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
                    st.session_state.is_viewer = user[2]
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

def get_metodi_pagamento():
    try:
        response = supabase.table("metodi_pagamento").select("nome").order("nome").execute()
        metodi = [r['nome'] for r in response.data]
        if not metodi:
            return ["Assegno", "Ri.Ba.", "Effetto", "Bonifico", "Contanti", "Altro"]
        return metodi
    except:
        return ["Assegno", "Ri.Ba.", "Effetto", "Bonifico", "Contanti", "Altro"]

def calcola_quote_amministrative(data_inizio, data_fine, includi_esterne=True):
    res_amm = supabase.table("costo_amministrativo").select("importo").gte("data", str(data_inizio)).lte("data", str(data_fine)).execute()
    tot_amm = sum(float(item['importo'] or 0) for item in res_amm.data)
    res_man = supabase.table("costo_manodopera").select("cantiere_id, ore, operaio").gte("data", str(data_inizio)).lte("data", str(data_fine)).execute()
    df_ore = pd.DataFrame(res_man.data)
    
    if df_ore.empty: return {'quote': {}, 'tot_amm': tot_amm, 'tot_amm_ripartito': 0, 'tot_ore': 0, 'ore_per_cantiere': {}}
    if not includi_esterne:
        res_operai = supabase.table("operai").select("nome").eq("tipo", "Interno").execute()
        operai_interni = [o['nome'] for o in res_operai.data]
        df_ore = df_ore[df_ore['operaio'].isin(operai_interni)]
    if df_ore.empty: return {'quote': {}, 'tot_amm': tot_amm, 'tot_amm_ripartito': 0, 'tot_ore': 0, 'ore_per_cantiere': {}}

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
                
    return {'quote': quote, 'tot_amm': tot_amm, 'tot_amm_ripartito': sum(quote.values()), 'tot_ore': tot_ore, 'ore_per_cantiere': ore_per_cantiere}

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
    
    col_btn1, col_btn2, col_btn3 = st.columns(3)
    with col_btn1:
        if st.button("👥 Anagrafica", use_container_width=True, key="home_btn_anagrafica"): st.session_state.current_page = "Anagrafica"; st.rerun()
    with col_btn2:
        if st.button("📉 Inserisci Costi", use_container_width=True, key="home_btn_costi"): st.session_state.current_page = "Costi"; st.rerun()
    with col_btn3:
        if st.button("💰 Incassi", use_container_width=True, key="home_btn_incassi"): st.session_state.current_page = "Incassi"; st.rerun()

    col_btn4, col_btn5, col_btn6 = st.columns(3)
    with col_btn4:
        if st.button("💸 Pagamenti e Riepilogo", use_container_width=True, key="home_btn_riepilogo"): st.session_state.current_page = "Riepilogo"; st.rerun()
    with col_btn5:
        if st.button("📅 Scadenze", use_container_width=True, key="home_btn_scadenze"): st.session_state.current_page = "Scadenze"; st.rerun()
    with col_btn6:
        if st.button("📈 Avanzamento Cantieri", use_container_width=True, key="home_btn_avanzamento"): st.session_state.current_page = "Avanzamento"; st.rerun()

    col_btn7, col_btn8 = st.columns(2)
    with col_btn7:
        if st.button("⚖️ Bilanci", use_container_width=True, key="home_btn_bilanci"): st.session_state.current_page = "Bilanci"; st.rerun()
    with col_btn8:
        if st.button("🖨️ Stampe", use_container_width=True, key="home_btn_stampe"): st.session_state.current_page = "Stampe"; st.rerun()

def page_anagrafiche():
    torna_alla_home()
    st.title("👥 Anagrafiche Generali")
    tab_cantieri, tab_operai, tab_fornitori, tab_categorie, tab_metodi = st.tabs([
        "🏗️ Cantieri", "👷 Operai", "🏢 Fornitori", "📑 Categorie Amministrative", "💳 Metodi Pagamento"
    ])
    
    with tab_cantieri:
        st.subheader("📋 Gestione Cantieri")
        if not st.session_state.is_viewer:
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
        st.divider()
        try:
            res = supabase.table("preventivi").select("*").execute()
            df = pd.DataFrame(res.data)
        except Exception as e: st.error(f"Errore: {e}"); df = pd.DataFrame()
        
        if not df.empty:
            df_display = df.copy()
            if 'data' in df_display.columns: df_display['data'] = df_display['data'].apply(formatta_data_italiana)
            st.dataframe(df_display, use_container_width=True)
            
            if not st.session_state.is_viewer:
                st.subheader("Gestisci Cantiere Selezionato")
                cantiere_sel = st.selectbox("Seleziona Cantiere:", df['id'].tolist(), format_func=lambda x: f"ID {x} - {df[df['id']==x]['indirizzo'].values[0]}", key="sel_cantiere")
                cantiere_data = df[df['id'] == cantiere_sel].iloc[0]
                col_az1, col_az2 = st.columns(2)
                if cantiere_data.get('stato', 'Attivo') == 'Attivo':
                    if col_az1.button("🔴 Chiudi Cantiere", use_container_width=True, key="btn_chiudi_cant"): supabase.table("preventivi").update({"stato": "Chiuso"}).eq("id", cantiere_sel).execute(); st.rerun()
                else:
                    if col_az1.button("🟢 Riapri Cantiere", use_container_width=True, key="btn_riapri_cant"): supabase.table("preventivi").update({"stato": "Attivo"}).eq("id", cantiere_sel).execute(); st.rerun()
                with col_az2:
                    if st.button("🗑️ Elimina Cantiere", type="primary", use_container_width=True, key="btn_elimina_cant"): st.session_state.confirm_delete_cantiere = True
                if st.session_state.get('confirm_delete_cantiere'):
                    st.warning("Sei sicuro? Questa azione è irreversibile.")
                    if st.button("Sì, elimina definitivamente", key="btn_conferma_elimina_cant"):
                        supabase.table("preventivi").delete().eq("id", cantiere_sel).execute()
                        st.session_state.confirm_delete_cantiere = False; st.rerun()
                with st.expander("✏️ Modifica Dati Cantiere"):
                    with st.form("modifica_cantiere_form"):
                        m_cliente = st.text_input("Cliente", value=cantiere_data['cliente'])
                        m_indirizzo = st.text_input("Indirizzo", value=cantiere_data['indirizzo'])
                        m_descrizione = st.text_input("Descrizione", value=cantiere_data['descrizione'])
                        m_importo_prev = st.number_input("Importo Preventivo (€)", value=float(cantiere_data['importo_prev']))
                        m_importo = st.number_input("Importo Contratto (€)", value=float(cantiere_data['importo_contratto']))
                        if st.form_submit_button("Salva Modifiche"):
                            supabase.table("preventivi").update({"cliente": m_cliente, "indirizzo": m_indirizzo, "descrizione": m_descrizione, "importo_prev": m_importo_prev, "importo_contratto": m_importo}).eq("id", cantiere_sel).execute()
                            st.success("Modifiche salvate!"); st.rerun()
        else: st.info("Nessun cantiere presente.")

    with tab_operai:
        filtro_tipo_operaio = st.radio("Filtra per tipo:", ["Tutti", "Interno", "Esterno"], horizontal=True, key="filtro_tipo_operaio")
        if not st.session_state.is_viewer:
            with st.expander("➕ Nuovo Operaio"):
                with st.form("nuovo_operaio", clear_on_submit=True):
                    nome = st.text_input("Nome Operaio")
                    ruolo = st.text_input("Ruolo")
                    tipo = st.selectbox("Tipo", ["Interno", "Esterno"])
                    costo = st.number_input("Costo Orario (€)", min_value=0.0, step=1.0)
                    if st.form_submit_button("Salva Operaio"):
                        if nome: supabase.table("operai").insert({"nome": nome, "ruolo": ruolo, "costo_orario": costo, "tipo": tipo}).execute(); st.rerun()
        try:
            res = supabase.table("operai").select("*").execute()
            df_op = pd.DataFrame(res.data)
            if not df_op.empty and filtro_tipo_operaio != "Tutti": df_op = df_op[df_op['tipo'] == filtro_tipo_operaio]
        except: df_op = pd.DataFrame()
        if not df_op.empty:
            st.dataframe(df_op.rename(columns={'id': 'ID', 'nome': 'Nome', 'ruolo': 'Ruolo', 'costo_orario': 'Costo Orario', 'tipo': 'Tipo'}), use_container_width=True)
            if not st.session_state.is_viewer:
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
                            supabase.table("operai").update({"nome": new_nome, "ruolo": new_ruolo, "costo_orario": new_costo, "tipo": new_tipo}).eq("nome", op_sel).execute(); st.rerun()
                with col2:
                    if st.button("Elimina Operaio", type="primary", key="btn_elimina_operaio"): supabase.table("operai").delete().eq("nome", op_sel).execute(); st.rerun()
        else: st.info("Nessun operaio trovato.")

    with tab_fornitori:
        if not st.session_state.is_viewer:
            with st.expander("➕ Nuovo Fornitore"):
                with st.form("nuovo_fornitore", clear_on_submit=True):
                    nome_f = st.text_input("Nome Fornitore")
                    piva_f = st.text_input("P.IVA")
                    contatto = st.text_input("Contatto")
                    if st.form_submit_button("Salva Fornitore"):
                        if nome_f: supabase.table("fornitori").insert({"nome": nome_f, "piva": piva_f, "contatto": contatto}).execute(); st.rerun()
        try:
            res = supabase.table("fornitori").select("*").execute()
            df_forn = pd.DataFrame(res.data)
        except: df_forn = pd.DataFrame()
        st.dataframe(df_forn, use_container_width=True)
        if not df_forn.empty and not st.session_state.is_viewer:
            st.subheader("Gestisci Fornitore")
            forn_sel = st.selectbox("Seleziona Fornitore", df_forn['nome'].tolist(), key="sel_fornitore")
            forn_data = df_forn[df_forn['nome'] == forn_sel].iloc[0]
            col1, col2 = st.columns(2)
            with col1:
                with st.form("modifica_fornitore"):
                    new_piva = st.text_input("P.IVA", value=forn_data['piva'])
                    new_contatto = st.text_input("Contatto", value=forn_data['contatto'])
                    if st.form_submit_button("Salva Modifiche"):
                        supabase.table("fornitori").update({"piva": new_piva, "contatto": new_contatto}).eq("nome", forn_sel).execute(); st.rerun()
            with col2:
                if st.button("Elimina Fornitore", type="primary", key="btn_elimina_fornitore"): supabase.table("fornitori").delete().eq("nome", forn_sel).execute(); st.rerun()

    with tab_categorie:
        if not st.session_state.is_viewer:
            with st.expander("➕ Nuova Categoria di Spesa"):
                with st.form("nuova_categoria", clear_on_submit=True):
                    nome_cat = st.text_input("Nome Categoria (es. Commercialista, Elettricità)")
                    if st.form_submit_button("Salva Categoria"):
                        if nome_cat:
                            try: supabase.table("categorie_amministrative").insert({"nome": nome_cat}).execute(); st.success("Categoria aggiunta!")
                            except: st.error("Questa categoria esiste già.")
                            st.rerun()
        try:
            res = supabase.table("categorie_amministrative").select("*").execute()
            df_cat = pd.DataFrame(res.data)
        except: df_cat = pd.DataFrame()
        st.dataframe(df_cat, use_container_width=True)
        if not df_cat.empty and not st.session_state.is_viewer:
            st.subheader("Gestisci Categoria")
            cat_sel = st.selectbox("Seleziona Categoria", df_cat['nome'].tolist(), key="sel_categoria")
            col1, col2 = st.columns(2)
            with col1:
                with st.form("modifica_categoria"):
                    new_nome = st.text_input("Nuovo Nome", value=cat_sel)
                    if st.form_submit_button("Rinomina"): supabase.table("categorie_amministrative").update({"nome": new_nome}).eq("nome", cat_sel).execute(); st.rerun()
            with col2:
                if st.button("Elimina Categoria", type="primary", key="btn_elimina_categoria"): supabase.table("categorie_amministrative").delete().eq("nome", cat_sel).execute(); st.rerun()

    # --- NUOVA TAB: METODI DI PAGAMENTO ---
    with tab_metodi:
        st.subheader("💳 Metodi di Pagamento")
        st.write("Gestisci i tipi di pagamento (Assegni, Ri.Ba., Bonifici, ecc.) che appariranno nelle scadenze e nei pagamenti postdatati.")
        
        if not st.session_state.is_viewer:
            with st.expander("➕ Nuovo Metodo di Pagamento"):
                with st.form("nuovo_metodo", clear_on_submit=True):
                    nome_met = st.text_input("Nome Metodo (es. Assegno, Ri.Ba., Bonifico)")
                    if st.form_submit_button("Salva Metodo"):
                        if nome_met:
                            try: 
                                supabase.table("metodi_pagamento").insert({"nome": nome_met}).execute()
                                st.success("Metodo aggiunto!")
                            except: 
                                st.error("Questo metodo esiste già.")
                            st.rerun()
        
        try:
            res = supabase.table("metodi_pagamento").select("*").order("nome").execute()
            df_met = pd.DataFrame(res.data)
        except: df_met = pd.DataFrame()
        
        if not df_met.empty:
            st.dataframe(df_met.rename(columns={'id': 'ID', 'nome': 'Nome Metodo'}), use_container_width=True)
            
            if not st.session_state.is_viewer:
                st.subheader("Gestisci Metodo")
                met_sel = st.selectbox("Seleziona Metodo", df_met['nome'].tolist(), key="sel_metodo")
                col1, col2 = st.columns(2)
                with col1:
                    with st.form("modifica_metodo"):
                        new_nome = st.text_input("Nuovo Nome", value=met_sel)
                        if st.form_submit_button("Rinomina"):
                            supabase.table("metodi_pagamento").update({"nome": new_nome}).eq("nome", met_sel).execute()
                            st.success("Metodo rinominato!"); st.rerun()
                with col2:
                    if st.button("Elimina Metodo", type="primary", key="btn_elimina_metodo"):
                        supabase.table("metodi_pagamento").delete().eq("nome", met_sel).execute()
                        st.success("Metodo eliminato!"); st.rerun()
        else:
            st.info("Nessun metodo di pagamento in anagrafica.")

def page_riepilogo():
    torna_alla_home()
    st.title("💸 Pagamenti e Riepilogo")
    
    # === SEZIONE 1: REGISTRA NUOVO PAGAMENTO ===
    if not st.session_state.is_viewer:
        st.subheader("➕ Registra Nuovo Pagamento")
        st.write("Scegli il tipo di costo a cui imputare il pagamento, poi inserisci i dettagli.")
        
        tipo_pagamento = st.radio(
            "A quale tipo di costo verrà imputato?",
            ["👷 Personale", "🏢 Fornitori", "📑 Amministrativo"],
            horizontal=True, key="tipo_pagamento_top"
        )
        
        if tipo_pagamento == "👷 Personale":
            with st.form("form_pag_top_operaio", clear_on_submit=True):
                col1, col2, col3 = st.columns(3)
                data_p = col1.date_input("Data", datetime.date.today(), format="DD/MM/YYYY")
                try: lista_op = get_operai()['nome'].tolist()
                except: lista_op = []
                operaio_sel = col2.selectbox("Operaio", lista_op if lista_op else ["Nessuno"])
                importo = col3.number_input("Importo (€)", min_value=0.01, step=10.0)
                descrizione = st.text_input("Descrizione (opzionale)", placeholder="Es. Acconto, Saldo...")
                
                if st.form_submit_button("💶 Salva Pagamento", type="primary"):
                    if operaio_sel != "Nessuno" and importo > 0:
                        supabase.table("pagamenti").insert({"data": data_p.strftime('%Y-%m-%d'), "tipo": "Operaio", "riferimento": operaio_sel, "importo": importo, "descrizione": descrizione or "Pagamento Generale"}).execute()
                        st.success(f"Pagamento di € {importo:,.2f} registrato per {operaio_sel}!"); st.rerun()
                    else: st.error("Seleziona un operaio e inserisci un importo valido.")
        
        elif tipo_pagamento == "🏢 Fornitori":
            with st.form("form_pag_top_fornitore", clear_on_submit=True):
                col1, col2, col3 = st.columns(3)
                data_p = col1.date_input("Data", datetime.date.today(), format="DD/MM/YYYY")
                try: lista_forn = get_fornitori()['nome'].tolist()
                except: lista_forn = []
                fornitore_sel = col2.selectbox("Fornitore", lista_forn if lista_forn else ["Nessuno"])
                importo = col3.number_input("Importo (€)", min_value=0.01, step=10.0)
                descrizione = st.text_input("Descrizione (opzionale)", placeholder="Es. Acconto, Saldo fattura...")
                
                if st.form_submit_button("💶 Salva Pagamento", type="primary"):
                    if fornitore_sel != "Nessuno" and importo > 0:
                        supabase.table("pagamenti").insert({"data": data_p.strftime('%Y-%m-%d'), "tipo": "Fornitore", "riferimento": fornitore_sel, "importo": importo, "descrizione": descrizione or "Pagamento Generale"}).execute()
                        st.success(f"Pagamento di € {importo:,.2f} registrato per {fornitore_sel}!"); st.rerun()
                    else: st.error("Seleziona un fornitore e inserisci un importo valido.")
        
        else:
            with st.form("form_pag_top_amministrativo", clear_on_submit=True):
                col1, col2, col3 = st.columns(3)
                data_p = col1.date_input("Data", datetime.date.today(), format="DD/MM/YYYY")
                try: lista_cat = [c['nome'] for c in supabase.table("categorie_amministrative").select("nome").execute().data]
                except: lista_cat = []
                categoria_sel = col2.selectbox("Categoria", lista_cat if lista_cat else ["Nessuna"])
                importo = col3.number_input("Importo (€)", min_value=0.01, step=10.0)
                descrizione = st.text_input("Descrizione (opzionale)", placeholder="Es. Acconto, Saldo...")
                
                if st.form_submit_button("💶 Salva Pagamento", type="primary"):
                    if categoria_sel != "Nessuna" and importo > 0:
                        supabase.table("pagamenti").insert({"data": data_p.strftime('%Y-%m-%d'), "tipo": "Amministrativo", "riferimento": categoria_sel, "importo": importo, "descrizione": descrizione or "Pagamento Generale"}).execute()
                        st.success(f"Pagamento di € {importo:,.2f} registrato per {categoria_sel}!"); st.rerun()
                    else: st.error("Seleziona una categoria e inserisci un importo valido.")

    st.divider()

    # === SEZIONE 2: VISUALIZZA, MODIFICA ED ELIMINA PAGAMENTI (CON FILTRI) ===
    if not st.session_state.is_viewer:
        # Inizializza la variabile di stato per il pagamento in modifica
        if 'edit_pag_id' not in st.session_state:
            st.session_state.edit_pag_id = None
        
        with st.expander("🔍 Visualizza, Modifica ed Elimina Pagamenti", expanded=True):
            try:
                res_pag = supabase.table("pagamenti").select("*").order("data", desc=True).execute()
                df_pag = pd.DataFrame(res_pag.data)
                
                if df_pag.empty:
                    st.info("Nessun pagamento registrato.")
                else:
                    df_pag['data_obj'] = pd.to_datetime(df_pag['data'])
                    
                    # --- FILTRI ---
                    col_f1, col_f2 = st.columns(2)
                    data_ini_f = col_f1.date_input("Dal", value=datetime.date.today().replace(month=1, day=1), format="DD/MM/YYYY", key="pagf_data_ini")
                    data_fin_f = col_f2.date_input("Al", value=datetime.date.today(), format="DD/MM/YYYY", key="pagf_data_fin")
                    
                    col_f3, col_f4, col_f5 = st.columns(3)
                    tipo_f = col_f3.selectbox("Tipo", ["Tutti", "Operaio", "Fornitore", "Amministrativo"], key="pagf_tipo")
                    
                    # Filtro beneficiario dinamico in base al tipo
                    if tipo_f == "Operaio":
                        try: lista_benef = ["Tutti"] + get_operai()['nome'].tolist()
                        except: lista_benef = ["Tutti"]
                    elif tipo_f == "Fornitore":
                        try: lista_benef = ["Tutti"] + get_fornitori()['nome'].tolist()
                        except: lista_benef = ["Tutti"]
                    elif tipo_f == "Amministrativo":
                        try: lista_benef = ["Tutti"] + [c['nome'] for c in supabase.table("categorie_amministrative").select("nome").execute().data]
                        except: lista_benef = ["Tutti"]
                    else:
                        lista_benef = ["Tutti"]
                    
                    benef_f = col_f4.selectbox("Beneficiario", lista_benef, key="pagf_benef")
                    testo_f = col_f5.text_input("Cerca descrizione", placeholder="Es. saldo, assegno...", key="pagf_testo")
                    
                    # --- APPLICAZIONE FILTRI ---
                    df_pag = df_pag[(df_pag['data_obj'].dt.date >= data_ini_f) & (df_pag['data_obj'].dt.date <= data_fin_f)]
                    
                    if tipo_f != "Tutti":
                        df_pag = df_pag[df_pag['tipo'] == tipo_f]
                    
                    if benef_f != "Tutti":
                        df_pag = df_pag[df_pag['riferimento'] == benef_f]
                    
                    if testo_f:
                        df_pag = df_pag[df_pag['descrizione'].fillna("").str.contains(testo_f, case=False, na=False)]
                    
                    # ============================================================
                    # FORM DI MODIFICA PAGAMENTO (visibile solo se un pagamento è in modifica)
                    # ============================================================
                    if st.session_state.edit_pag_id is not None:
                        res_edit = supabase.table("pagamenti").select("*").eq("id", st.session_state.edit_pag_id).execute()
                        if not res_edit.data:
                            # Pagamento non trovato (es. eliminato in altro modo): reset
                            st.session_state.edit_pag_id = None
                        else:
                            pag_sel = res_edit.data[0]
                            st.markdown(f"#### ✏️ Modifica Pagamento ID {pag_sel['id']}")
                            
                            col_e1, col_e2, col_e3 = st.columns(3)
                            edit_data = col_e1.date_input(
                                "Data",
                                value=pd.to_datetime(pag_sel['data']).date(),
                                format="DD/MM/YYYY",
                                key=f"edit_data_{pag_sel['id']}"
                            )
                            edit_importo = col_e2.number_input(
                                "Importo (€)",
                                min_value=0.01,
                                value=float(pag_sel['importo']),
                                step=10.0,
                                key=f"edit_imp_{pag_sel['id']}"
                            )
                            
                            tipi_pag = ["Operaio", "Fornitore", "Amministrativo"]
                            idx_tipo = tipi_pag.index(pag_sel['tipo']) if pag_sel['tipo'] in tipi_pag else 0
                            edit_tipo = col_e3.selectbox("Tipo", tipi_pag, index=idx_tipo, key=f"edit_tipo_{pag_sel['id']}")
                            
                            # Lista beneficiari coerente col tipo selezionato
                            if edit_tipo == "Operaio":
                                try: lista_rif = get_operai()['nome'].tolist()
                                except: lista_rif = []
                            elif edit_tipo == "Fornitore":
                                try: lista_rif = get_fornitori()['nome'].tolist()
                                except: lista_rif = []
                            else:
                                try: lista_rif = [c['nome'] for c in supabase.table("categorie_amministrative").select("nome").execute().data]
                                except: lista_rif = []
                            
                            # Se siamo ancora sul tipo originale, preserviamo il riferimento
                            # anche se non fosse più in anagrafica (per non perderlo)
                            if edit_tipo == pag_sel['tipo'] and pag_sel['riferimento'] not in lista_rif:
                                lista_rif = [pag_sel['riferimento']] + lista_rif
                            
                            if not lista_rif:
                                lista_rif = [pag_sel['riferimento']]
                            
                            idx_rif = lista_rif.index(pag_sel['riferimento']) if pag_sel['riferimento'] in lista_rif else 0
                            # La chiave include edit_tipo: cambiando tipo si resetta il selectbox
                            # e l'index punta al primo elemento della nuova lista
                            edit_rif = st.selectbox(
                                "Beneficiario / Categoria",
                                lista_rif,
                                index=idx_rif,
                                key=f"edit_rif_{pag_sel['id']}_{edit_tipo}"
                            )
                            
                            edit_desc = st.text_input(
                                "Descrizione",
                                value=pag_sel['descrizione'] or "",
                                key=f"edit_desc_{pag_sel['id']}"
                            )
                            
                            col_b1, col_b2 = st.columns(2)
                            if col_b1.button("💾 Salva Modifiche", type="primary", use_container_width=True, key=f"edit_save_{pag_sel['id']}"):
                                supabase.table("pagamenti").update({
                                    "data": edit_data.strftime('%Y-%m-%d'),
                                    "tipo": edit_tipo,
                                    "riferimento": edit_rif,
                                    "importo": edit_importo,
                                    "descrizione": edit_desc or "Pagamento Generale"
                                }).eq("id", pag_sel['id']).execute()
                                st.session_state.edit_pag_id = None
                                st.success(f"Pagamento ID {pag_sel['id']} aggiornato!")
                                st.rerun()
                            if col_b2.button("❌ Annulla", use_container_width=True, key=f"edit_cancel_{pag_sel['id']}"):
                                st.session_state.edit_pag_id = None
                                st.rerun()
                            
                            st.divider()
                    
                    # --- ORDINAMENTO E VISUALIZZAZIONE LISTA ---
                    df_pag = df_pag.sort_values('data_obj', ascending=False).reset_index(drop=True)
                    
                    if df_pag.empty:
                        st.info("Nessun pagamento trovato con i filtri selezionati.")
                    else:
                        st.markdown(f"**{len(df_pag)} pagamenti trovati** — Totale filtrato: **€ {df_pag['importo'].sum():,.2f}**")
                        
                        # Intestazione della tabella
                        col_h1, col_h2, col_h3, col_h4, col_h5, col_h6 = st.columns([1, 1.2, 1.5, 2.3, 1.2, 0.9])
                        col_h1.markdown("**Data**")
                        col_h2.markdown("**Tipo**")
                        col_h3.markdown("**Beneficiario**")
                        col_h4.markdown("**Descrizione**")
                        col_h5.markdown("**Importo (€)**")
                        col_h6.markdown("**Azioni**")
                        st.divider()
                        
                        # Una riga per ogni pagamento, con pulsanti di modifica ed eliminazione
                        for _, row in df_pag.iterrows():
                            col_1, col_2, col_3, col_4, col_5, col_6 = st.columns([1, 1.2, 1.5, 2.3, 1.2, 0.9])
                            col_1.write(formatta_data_italiana(row['data']))
                            col_2.write(str(row['tipo']))
                            col_3.write(str(row['riferimento']))
                            col_4.write(str(row['descrizione'] or ""))
                            col_5.write(f"€ {float(row['importo']):,.2f}")
                            with col_6:
                                col_ae, col_ad = st.columns(2)
                                if col_ae.button("✏️", key=f"edit_pag_{row['id']}", help=f"Modifica pagamento ID {row['id']}"):
                                    st.session_state.edit_pag_id = row['id']
                                    st.rerun()
                                if col_ad.button("🗑️", key=f"del_pag_{row['id']}", help=f"Elimina pagamento ID {row['id']}"):
                                    supabase.table("scadenze").delete().eq("pagamento_rif_id", row['id']).execute()
                                    supabase.table("pagamenti").delete().eq("id", row['id']).execute()
                                    # Se stavo modificando proprio questo pagamento, chiudi il form
                                    if st.session_state.get('edit_pag_id') == row['id']:
                                        st.session_state.edit_pag_id = None
                                    st.success(f"Pagamento ID {row['id']} eliminato!")
                                    st.rerun()
            except Exception as e:
                st.error(f"Errore nel recupero dei pagamenti: {e}")
def page_utenti():
    torna_alla_home()
    st.title("👤 Gestione Utenti")
    with st.expander("➕ Nuovo Utente"):
        with st.form("nuovo_utente", clear_on_submit=True):
            col1, col2 = st.columns(2)
            new_user = col1.text_input("Username")
            new_pass = col2.text_input("Password", type="password")
            col3, col4 = st.columns(2)
            is_admin_new = col3.checkbox("Amministratore")
            is_viewer_new = col4.checkbox("Sola Lettura (Visualizzatore)")
            if st.form_submit_button("Crea Utente"):
                if new_user and new_pass:
                    hashed_pw = hashlib.sha256(new_pass.encode()).hexdigest()
                    try: 
                        supabase.table("users").insert({"username": new_user, "password_hash": hashed_pw, "is_admin": is_admin_new, "is_viewer": is_viewer_new}).execute()
                        st.success(f"Utente '{new_user}' creato!")
                    except: st.error("Questo username esiste già.")
                    st.rerun()
    st.subheader("👥 Utenti Registrati")
    try:
        res = supabase.table("users").select("username, is_admin, is_viewer").execute()
        df_users = pd.DataFrame(res.data)
    except: df_users = pd.DataFrame()
    if not df_users.empty:
        df_users_disp = df_users.copy()
        df_users_disp['is_admin'] = df_users_disp['is_admin'].apply(lambda x: "Sì" if x else "No")
        df_users_disp['is_viewer'] = df_users_disp['is_viewer'].apply(lambda x: "Sì" if x else "No")
        st.dataframe(df_users_disp.rename(columns={'username': 'Username', 'is_admin': 'Amministratore', 'is_viewer': 'Sola Lettura'}), use_container_width=True)
        
        st.subheader("Gestisci Utente")
        user_sel = st.selectbox("Seleziona Utente", df_users['username'].tolist(), key="sel_user_gest")
        
        if user_sel == "admin":
            st.info("L'utente 'admin' non può essere modificato o eliminato.")
        else:
            user_data = df_users[df_users['username'] == user_sel].iloc[0]
            col1, col2 = st.columns(2)
            with col1:
                with st.form("modifica_utente"):
                    new_password = st.text_input("Nuova Password (lascia vuoto per non cambiare)", type="password")
                    new_admin_status = st.checkbox("Amministratore", value=bool(user_data['is_admin']))
                    new_viewer_status = st.checkbox("Sola Lettura", value=bool(user_data['is_viewer']))
                    if st.form_submit_button("Aggiorna Utente"):
                        update_data = {"is_admin": new_admin_status, "is_viewer": new_viewer_status}
                        if new_password: update_data["password_hash"] = hashlib.sha256(new_password.encode()).hexdigest()
                        supabase.table("users").update(update_data).eq("username", user_sel).execute()
                        st.success("Utente aggiornato!"); st.rerun()
            with col2:
                if st.button("Elimina Utente", type="primary", key="btn_elimina_utente"): 
                    supabase.table("users").delete().eq("username", user_sel).execute(); st.rerun()

def page_costi():
    torna_alla_home()
    st.title("📉 Inserimento Costi")
    try:
        df_cantieri = get_cantieri(); df_operai = get_operai(); df_fornitori = get_fornitori()
    except: st.error("Errore db"); return
    if df_cantieri.empty: st.warning("Crea un cantiere prima!"); return

    if "modifica_costo_attiva" not in st.session_state: st.session_state.modifica_costo_attiva = False
    if "costo_da_modificare" not in st.session_state: st.session_state.costo_da_modificare = None

    if not st.session_state.is_viewer:
        # ============================================================
        # MODALITÀ MODIFICA: nasconde le tab e mostra solo il form
        # ============================================================
        if st.session_state.modifica_costo_attiva and st.session_state.costo_da_modificare:
            id_mod = st.session_state.costo_da_modificare
            prefix = id_mod.split("-")[0]
            real_id = int(id_mod.split("-")[1])
            
            if prefix == "M":
                st.subheader("✏️ Modifica Costo Personale")
                res = supabase.table("costo_manodopera").select("*").eq("id", real_id).execute()
                if res.data:
                    row = res.data[0]
                    with st.form("form_mod_man"):
                        col1, col2 = st.columns(2)
                        m_data = col1.date_input("Data", value=pd.to_datetime(row['data']).date(), format="DD/MM/YYYY")
                        idx_cant = df_cantieri['id'].tolist().index(row['cantiere_id']) if row['cantiere_id'] in df_cantieri['id'].tolist() else 0
                        m_cantiere = col2.selectbox("Cantiere", df_cantieri['id'].tolist(), index=idx_cant, format_func=lambda x: df_cantieri[df_cantieri['id']==x]['indirizzo'].values[0])
                        col3, col4 = st.columns(2)
                        idx_op = df_operai['nome'].tolist().index(row['operaio']) if row['operaio'] in df_operai['nome'].tolist() else 0
                        m_operaio = col3.selectbox("Operaio", df_operai['nome'].tolist(), index=idx_op)
                        m_costo = col4.number_input("Costo Orario (€)", min_value=0.0, step=1.0, value=float(row['costo_orario']))
                        m_ore = st.number_input("Ore", min_value=0.0, step=0.5, value=float(row['ore']))
                        m_desc = st.text_input("Descrizione", value=row['descrizione'] or "")
                        col_btn1, col_btn2 = st.columns(2)
                        if col_btn1.form_submit_button("Salva Modifiche", type="primary"):
                            supabase.table("costo_manodopera").update({"data": m_data.strftime('%Y-%m-%d'), "cantiere_id": m_cantiere, "operaio": m_operaio, "ore": float(m_ore), "costo_orario": float(m_costo), "descrizione": m_desc, "totale": float(m_ore)*float(m_costo)}).eq("id", real_id).execute()
                            st.session_state.modifica_costo_attiva = False; st.session_state.costo_da_modificare = None
                            st.success("Modifiche salvate!"); st.rerun()
                        if col_btn2.form_submit_button("Annulla"):
                            st.session_state.modifica_costo_attiva = False; st.session_state.costo_da_modificare = None
                            st.rerun()
                else:
                    st.error("Costo non trovato (forse è stato eliminato).")
                    if st.button("Torna alla lista"):
                        st.session_state.modifica_costo_attiva = False; st.session_state.costo_da_modificare = None
                        st.rerun()

            elif prefix == "Mat":
                st.subheader("✏️ Modifica Costo Materiale")
                res = supabase.table("costo_materiali").select("*").eq("id", real_id).execute()
                if res.data:
                    row = res.data[0]
                    with st.form("form_mod_mat"):
                        col1, col2 = st.columns(2)
                        m_data = col1.date_input("Data", value=pd.to_datetime(row['data']).date(), format="DD/MM/YYYY")
                        idx_cant = df_cantieri['id'].tolist().index(row['cantiere_id']) if row['cantiere_id'] in df_cantieri['id'].tolist() else 0
                        m_cantiere = col2.selectbox("Cantiere", df_cantieri['id'].tolist(), index=idx_cant, format_func=lambda x: df_cantieri[df_cantieri['id']==x]['indirizzo'].values[0])
                        col3, col4 = st.columns(2)
                        idx_forn = df_fornitori['nome'].tolist().index(row['fornitore']) if row['fornitore'] in df_fornitori['nome'].tolist() else 0
                        m_fornitore = col3.selectbox("Fornitore", df_fornitori['nome'].tolist(), index=idx_forn)
                        m_doc = col4.text_input("N. Documento", value=row['documento'] or "")
                        col5, col6 = st.columns(2)
                        m_imp = col5.number_input("Imponibile (€)", min_value=0.0, step=10.0, value=float(row['imponibile']))
                        m_iva = col6.number_input("IVA (%)", min_value=0.0, value=float(row['iva']), step=1.0)
                        col_btn1, col_btn2 = st.columns(2)
                        if col_btn1.form_submit_button("Salva Modifiche", type="primary"):
                            tot = m_imp + (m_imp * m_iva / 100)
                            supabase.table("costo_materiali").update({"data": m_data.strftime('%Y-%m-%d'), "cantiere_id": m_cantiere, "fornitore": m_fornitore, "documento": m_doc, "imponibile": m_imp, "iva": m_iva, "totale": tot}).eq("id", real_id).execute()
                            st.session_state.modifica_costo_attiva = False; st.session_state.costo_da_modificare = None
                            st.success("Modifiche salvate!"); st.rerun()
                        if col_btn2.form_submit_button("Annulla"):
                            st.session_state.modifica_costo_attiva = False; st.session_state.costo_da_modificare = None
                            st.rerun()
                else:
                    st.error("Costo non trovato (forse è stato eliminato).")
                    if st.button("Torna alla lista"):
                        st.session_state.modifica_costo_attiva = False; st.session_state.costo_da_modificare = None
                        st.rerun()

            elif prefix == "Amm":
                st.subheader("✏️ Modifica Costo Amministrativo")
                res = supabase.table("costo_amministrativo").select("*").eq("id", real_id).execute()
                if res.data:
                    row = res.data[0]
                    try: lista_cat = [c['nome'] for c in supabase.table("categorie_amministrative").select("nome").execute().data]
                    except: lista_cat = []
                    with st.form("form_mod_amm"):
                        col1, col2 = st.columns(2)
                        m_data = col1.date_input("Data", value=pd.to_datetime(row['data']).date(), format="DD/MM/YYYY")
                        idx_cat = lista_cat.index(row['descrizione']) if row['descrizione'] in lista_cat else 0
                        m_categoria = col2.selectbox("Categoria", lista_cat, index=idx_cat)
                        m_imp = st.number_input("Importo (€)", min_value=0.0, step=10.0, value=float(row['importo']))
                        col_btn1, col_btn2 = st.columns(2)
                        if col_btn1.form_submit_button("Salva Modifiche", type="primary"):
                            supabase.table("costo_amministrativo").update({"data": m_data.strftime('%Y-%m-%d'), "descrizione": m_categoria, "importo": m_imp}).eq("id", real_id).execute()
                            st.session_state.modifica_costo_attiva = False; st.session_state.costo_da_modificare = None
                            st.success("Modifiche salvate!"); st.rerun()
                        if col_btn2.form_submit_button("Annulla"):
                            st.session_state.modifica_costo_attiva = False; st.session_state.costo_da_modificare = None
                            st.rerun()
                else:
                    st.error("Costo non trovato (forse è stato eliminato).")
                    if st.button("Torna alla lista"):
                        st.session_state.modifica_costo_attiva = False; st.session_state.costo_da_modificare = None
                        st.rerun()
        else:
            # ============================================================
            # MODALITÀ INSERIMENTO (TABS)
            # ============================================================
            tab1, tab2, tab3 = st.tabs(["Costo Personale", "Costo Materiale", "Costo Amministrativo"])
            
            with tab1:
                st.subheader("Registra Ore")
                col1, col2 = st.columns(2)
                data_m = col1.date_input("Data", datetime.date.today(), format="DD/MM/YYYY", key="data_manodopera")
                cantiere_m = col2.selectbox("Cantiere", df_cantieri['id'].tolist(), format_func=lambda x: df_cantieri[df_cantieri['id']==x]['indirizzo'].values[0], key="cant_manodopera")
                if not df_operai.empty:
                    col3, col4 = st.columns(2)
                    operaio_sel = col3.selectbox("Operaio", df_operai['nome'].tolist(), key="op_manodopera")
                    if operaio_sel:
                        match_op = df_operai[df_operai['nome'] == operaio_sel]
                        col3.info(f"Tipo: **{match_op['tipo'].values[0]}**")
                        costo_orario = col4.number_input("Costo Orario (€)", min_value=0.0, step=1.0, value=float(match_op['costo_orario'].values[0]), key=f"costo_{operaio_sel}")
                        ore = st.number_input("Ore", min_value=0.0, step=0.5, key="ore")
                        desc = st.text_input("Descrizione", key="desc_lav")
                        if st.button("Salva Costo Personale", type="primary"):
                            if ore > 0:
                                supabase.table("costo_manodopera").insert({"data": data_m.strftime('%Y-%m-%d'), "cantiere_id": int(cantiere_m), "operaio": operaio_sel, "descrizione": desc or "", "ore": float(ore), "costo_orario": float(costo_orario), "totale": float(ore) * float(costo_orario)}).execute()
                                st.success("Costo salvato!"); st.rerun()

            with tab2:
                with st.form("form_mat", clear_on_submit=True):
                    st.subheader("Registra Materiale")
                    col1, col2 = st.columns(2)
                    data_mat = col1.date_input("Data", datetime.date.today(), format="DD/MM/YYYY", key="data_mat")
                    cantiere_mat = col2.selectbox("Cantiere", df_cantieri['id'].tolist(), format_func=lambda x: df_cantieri[df_cantieri['id']==x]['indirizzo'].values[0], key="cant_mat")
                    if not df_fornitori.empty:
                        col3, col4 = st.columns(2)
                        fornitore = col3.selectbox("Fornitore", df_fornitori['nome'].tolist(), key="forn_mat")
                        doc = col4.text_input("N. Documento", key="doc_mat")
                        col5, col6 = st.columns(2)
                        imp = col5.number_input("Imponibile (€)", min_value=0.0, step=10.0, key="imp_mat")
                        iva = col6.number_input("IVA (%)", min_value=0.0, value=22.0, step=1.0, key="iva_mat")
                        if st.form_submit_button("Salva Materiale"):
                            supabase.table("costo_materiali").insert({"data": data_mat.strftime('%Y-%m-%d'), "cantiere_id": cantiere_mat, "fornitore": fornitore, "documento": doc, "imponibile": imp, "iva": iva, "totale": imp + (imp * iva / 100)}).execute()
                            st.success("Costo registrato!"); st.rerun()

            with tab3:
                st.subheader("Registra Costo Amministrativo")
                try: lista_cat = [c['nome'] for c in supabase.table("categorie_amministrative").select("nome").execute().data]
                except: lista_cat = []
                with st.form("form_amm", clear_on_submit=True):
                    col1, col2 = st.columns(2)
                    data_amm = col1.date_input("Data", datetime.date.today(), format="DD/MM/YYYY", key="data_amm")
                    if lista_cat: desc_amm = col2.selectbox("Categoria", lista_cat, key="desc_amm")
                    else: st.warning("Nessuna categoria."); desc_amm = None
                    imp_amm = st.number_input("Importo (€)", min_value=0.0, step=10.0, key="imp_amm")
                    if st.form_submit_button("Salva Costo"):
                        if desc_amm and imp_amm > 0:
                            supabase.table("costo_amministrativo").insert({"data": data_amm.strftime('%Y-%m-%d'), "descrizione": desc_amm, "importo": imp_amm}).execute()
                            st.success("Costo registrato!"); st.rerun()
    else:
        st.info("Modalità Sola Lettura: non puoi inserire o modificare costi.")

    # === ELENCO COSTI (invariato) ===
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
    except Exception as e: st.error(f"Errore caricamento costi: {e}")

    if not costi_list: st.info("Nessun costo trovato.")
    else:
        df_costi = pd.DataFrame(costi_list).sort_values("Data", ascending=False)
        cant_map = {r['id']: r['indirizzo'] for r in df_cantieri.to_dict('records')}
        df_costi['Cantiere'] = df_costi['Cantiere'].apply(lambda x: cant_map.get(x, x) if isinstance(x, int) else x)
        
        if filtro_testo:
            mask = (df_costi['Cantiere'].astype(str).str.contains(filtro_testo, case=False, na=False) | df_costi['Descrizione'].astype(str).str.contains(filtro_testo, case=False, na=False))
            df_costi = df_costi[mask]

        if df_costi.empty: st.info("Nessun costo trovato con questi filtri.")
        else:
            for index, row in df_costi.iterrows():
                col_dati, col_mod, col_del = st.columns([7, 1.5, 1.5])
                with col_dati: st.markdown(f"**{row['Tipo']}** | {formatta_data_italiana(row['Data'])} | {row['Cantiere']} | {row['Descrizione']} | **€ {row['Totale']:,.2f}**")
                if not st.session_state.is_viewer:
                    with col_mod:
                        if st.button("✏️ Modifica", key=f"mod_{row['ID_Unico']}"):
                            st.session_state.modifica_costo_attiva = True; st.session_state.costo_da_modificare = row['ID_Unico']; st.rerun()
                    with col_del:
                        if st.button("🗑️ Elimina", key=f"del_{row['ID_Unico']}"):
                            tipo_c = row['ID_Unico'].split("-")[0]; real_id = int(row['ID_Unico'].split("-")[1])
                            if tipo_c == "M": supabase.table("costo_manodopera").delete().eq("id", real_id).execute()
                            elif tipo_c == "Mat": supabase.table("costo_materiali").delete().eq("id", real_id).execute()
                            elif tipo_c == "Amm": supabase.table("costo_amministrativo").delete().eq("id", real_id).execute()
                            st.success("Costo eliminato!"); st.rerun()
            st.divider()
            st.markdown(f"### Totale dei costi filtrati: **€ {df_costi['Totale'].sum():,.2f}**")

def page_incassi():
    torna_alla_home()
    st.title("💰 Gestione Incassi")
    
    df_cantieri = get_cantieri()
    if df_cantieri.empty:
        st.warning("Devi prima creare un cantiere!")
        return

    if "modifica_incasso_attiva" not in st.session_state: st.session_state.modifica_incasso_attiva = False
    if "incasso_da_modificare" not in st.session_state: st.session_state.incasso_da_modificare = None

    # --- FORM IN ALTO: INSERIMENTO O MODIFICA ---
    if not st.session_state.is_viewer:
        if st.session_state.modifica_incasso_attiva and st.session_state.incasso_da_modificare:
            st.subheader("✏️ Modifica Incasso")
            id_incasso = st.session_state.incasso_da_modificare
            res_inc = supabase.table("incassi").select("*").eq("id", id_incasso).execute()
            
            if not res_inc.data:
                st.warning("Questo incasso non esiste più. La modifica è stata annullata.")
                st.session_state.modifica_incasso_attiva = False; st.session_state.incasso_da_modificare = None
                st.rerun()
            else:
                inc_data = res_inc.data[0]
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
                    
                    col_btn1, col_btn2 = st.columns(2)
                    if col_btn1.form_submit_button("Salva Modifiche", type="primary"):
                        nuovo_totale = m_imponibile + (m_imponibile * m_iva / 100)
                        supabase.table("incassi").update({
                            "data": m_data.strftime('%Y-%m-%d'), "cantiere_id": m_cantiere, "fattura": m_fattura,
                            "imponibile": m_imponibile, "iva": m_iva, "totale": nuovo_totale
                        }).eq("id", id_incasso).execute()
                        st.session_state.modifica_incasso_attiva = False; st.session_state.incasso_da_modificare = None
                        st.success("Incasso aggiornato!"); st.rerun()
                    if col_btn2.form_submit_button("Annulla"):
                        st.session_state.modifica_incasso_attiva = False; st.session_state.incasso_da_modificare = None
                        st.rerun()
        else:
            with st.expander("➕ Registra Nuovo Incasso", expanded=True):
                with st.form("nuovo_incasso", clear_on_submit=True):
                    col1, col2 = st.columns(2)
                    data_i = col1.date_input("Data Fattura", datetime.date.today(), format="DD/MM/YYYY", key="data_incasso")
                    cantiere_i = col2.selectbox("Cantiere", df_cantieri['id'].tolist(), format_func=lambda x: df_cantieri[df_cantieri['id']==x]['indirizzo'].values[0], key="cant_incasso")
                    
                    col3, col4, col5 = st.columns(3)
                    fattura = col3.text_input("N. Fattura", key="num_fattura")
                    imponibile = col4.number_input("Imponibile (€)", min_value=0.0, step=100.0, key="imp_incasso")
                    iva = col5.number_input("Aliquota IVA (%)", min_value=0.0, value=22.0, step=1.0, key="iva_incasso")
                    
                    if st.form_submit_button("Salva Incasso"):
                        try:
                            totale = imponibile + (imponibile * iva / 100)
                            supabase.table("incassi").insert({
                                "data": data_i.strftime('%Y-%m-%d'), 
                                "cantiere_id": int(cantiere_i), 
                                "fattura": fattura, 
                                "imponibile": imponibile, 
                                "iva": iva, 
                                "totale": totale
                            }).execute()
                            st.success("Incasso registrato con successo!"); st.rerun()
                        except Exception as e:
                            st.error(f"Errore durante il salvataggio: {e}")
                            st.write("Dettagli:", {"data": data_i.strftime('%Y-%m-%d'), "cantiere_id": cantiere_i, "fattura": fattura, "imponibile": imponibile, "iva": iva})
    else:
        st.info("Modalità Sola Lettura: non puoi registrare nuovi incassi.")

    st.divider()

    # --- FILTRI E ELENCO ---
    with st.expander("🔍 Filtra gli incassi", expanded=True):
        col_f1, col_f2, col_f3 = st.columns(3)
        data_inizio_f = col_f1.date_input("Dal", value=datetime.date.today().replace(month=1, day=1), format="DD/MM/YYYY", key="inc_data_inizio")
        data_fine_f = col_f2.date_input("Al", value=datetime.date.today(), format="DD/MM/YYYY", key="inc_data_fine")
        opzioni_cantieri = ["Tutti i cantieri"] + [f"{row['id']} - {row['indirizzo']}" for _, row in df_cantieri.iterrows()]
        filtro_cantiere = col_f3.selectbox("Cantiere", opzioni_cantieri, key="inc_filtro_cantiere")

    try:
        res = supabase.table("incassi").select("*").gte("data", str(data_inizio_f)).lte("data", str(data_fine_f)).execute()
        df = pd.DataFrame(res.data)
    except Exception as e: st.error(f"Errore caricamento incassi: {e}"); return

    if df.empty: st.info("Nessun incasso trovato.")
    else:
        cant_map = {r['id']: r['indirizzo'] for r in df_cantieri.to_dict('records')}
        df['Cantiere'] = df['cantiere_id'].apply(lambda x: cant_map.get(x, "Sconosciuto"))
        if filtro_cantiere != "Tutti i cantieri":
            cid_filtro = int(filtro_cantiere.split(" - ")[0])
            df = df[df['cantiere_id'] == cid_filtro]
            
        if df.empty: st.info("Nessun incasso trovato con questi filtri.")
        else:
            df = df.sort_values("data", ascending=False)
            for _, row in df.iterrows():
                col_dati, col_mod, col_del = st.columns([7, 1.5, 1.5])
                with col_dati:
                    data_it = formatta_data_italiana(row['data'])
                    st.markdown(f"**{data_it}** | {row['Cantiere']} | Fattura: **{row['fattura']}** | Imponibile: € {row['imponibile']:,.2f} | IVA: {row['iva']}% | **Totale: € {row['totale']:,.2f}**")
                if not st.session_state.is_viewer:
                    with col_mod:
                        if st.button("✏️ Modifica", key=f"mod_inc_{row['id']}"):
                            st.session_state.modifica_incasso_attiva = True; st.session_state.incasso_da_modificare = row['id']; st.rerun()
                    with col_del:
                        if st.button("🗑️ Elimina", key=f"del_inc_{row['id']}"):
                            supabase.table("incassi").delete().eq("id", row['id']).execute()
                            st.success("Incasso eliminato!"); st.rerun()
            st.divider()
            st.markdown(f"### Totale Incassi Filtrati: **€ {df['totale'].sum():,.2f}** (Imponibile: € {df['imponibile'].sum():,.2f})")

def page_scadenze():
    import calendar
    torna_alla_home()
    st.title("📅 Gestione Scadenze e Pagamenti Emessi")
    st.write("Registra Assegni, Ri.Ba., Effetti e altre scadenze future.")
    
    try:
        df_operai = get_operai()
        df_fornitori = get_fornitori()
        res_cat = supabase.table("categorie_amministrative").select("nome").execute()
        lista_categorie = [c['nome'] for c in res_cat.data]
        df_cantieri = get_cantieri()
    except: st.error("Errore caricamento anagrafica."); return

    opzioni_cantieri = [(row['indirizzo'], row['id']) for _, row in df_cantieri.iterrows()]

    if not st.session_state.is_viewer:
        with st.expander("➕ Registra Nuova Scadenza"):
            with st.form("form_nuova_scadenza", clear_on_submit=True):
                col1, col2, col3 = st.columns(3)
                data_em = col1.date_input("Data Emissione", datetime.date.today(), format="DD/MM/YYYY")
                data_sc = col2.date_input("Data Prima Scadenza", datetime.date.today() + datetime.timedelta(days=30), format="DD/MM/YYYY")
                lista_metodi = get_metodi_pagamento()
                tipo_scad = col3.selectbox("Tipo", lista_metodi)
                
                col4, col5 = st.columns(2)
                # Solo Fornitori: Operai e Amministrativo non sono più visibili
                benef_list = df_fornitori['nome'].tolist() if not df_fornitori.empty else []
                beneficiario = col4.selectbox("Fornitore", benef_list if benef_list else ["Nessuno"])
                num_rate = col5.number_input("Numero Rate", min_value=1, max_value=120, value=1, step=1)
                
                col6, col7 = st.columns(2)
                importo = col6.number_input("Importo Totale (€)", min_value=0.0, step=10.0)
                note = col7.text_input("Note (es. N. Assegno, Fattura)")
                
                if st.form_submit_button("Salva Scadenza"):
                    if beneficiario and beneficiario != "Nessuno" and importo > 0:
                        if num_rate > 1 and importo < num_rate * 0.01:
                            st.error("Importo troppo basso per il numero di rate selezionato.")
                        else:
                            # Calcolo rate: rata base arrotondata al centesimo, ultima assorbe lo scarto
                            rata_base = round(float(importo) / num_rate, 2)
                            rate_importi = [rata_base] * (num_rate - 1)
                            ultima_rata = round(float(importo) - rata_base * (num_rate - 1), 2)
                            rate_importi.append(ultima_rata)

                            # Date: prima rata = data_sc; rate successive = ultimo giorno del mese successivo progressivo
                            date_rate = []
                            for i in range(num_rate):
                                if i == 0:
                                    date_rate.append(data_sc)
                                else:
                                    m = data_sc.month + i
                                    y = data_sc.year + (m - 1) // 12
                                    m = (m - 1) % 12 + 1
                                    last_day = calendar.monthrange(y, m)[1]
                                    date_rate.append(datetime.date(y, m, last_day))

                            pag_ids = []
                            scad_ids = []
                            try:
                                # 1) Creo i pagamenti nel mastro (uno per rata)
                                for i, (data_rata, imp_rata) in enumerate(zip(date_rate, rate_importi), start=1):
                                    desc_pag = f"Pagamento scadenza ({tipo_scad})"
                                    if num_rate > 1:
                                        desc_pag += f" rata {i}/{num_rate}"
                                    if note:
                                        desc_pag += f": {note}"
                                    res_pag = supabase.table("pagamenti").insert({
                                        "data": data_em.strftime('%Y-%m-%d'),
                                        "tipo": "Fornitore",
                                        "riferimento": beneficiario,
                                        "importo": float(imp_rata),
                                        "descrizione": desc_pag
                                    }).execute()
                                    pag_id = res_pag.data[0]['id'] if res_pag.data else None
                                    pag_ids.append(pag_id)

                                # 2) Creo le scadenze collegate ai pagamenti
                                for i, (data_rata, imp_rata) in enumerate(zip(date_rate, rate_importi)):
                                    dati_scad = {
                                        "data_emissione": data_em.strftime('%Y-%m-%d'),
                                        "data_scadenza": data_rata.strftime('%Y-%m-%d'),
                                        "tipo": tipo_scad,
                                        "categoria_beneficiario": "Fornitore",
                                        "beneficiario": beneficiario,
                                        "importo": float(imp_rata),
                                        "note": note,
                                        "stato": "Da Pagare"
                                    }
                                    if pag_ids[i] is not None:
                                        dati_scad["pagamento_rif_id"] = pag_ids[i]
                                    res_scad = supabase.table("scadenze").insert(dati_scad).execute()
                                    if res_scad.data:
                                        scad_ids.append(res_scad.data[0]['id'])

                                st.success(f"{num_rate} scadenza/e registrata/e e {len([p for p in pag_ids if p])} pagamento/i creati nel mastro del fornitore.")
                                st.rerun()
                            except Exception as e:
                                # Rollback: elimino scadenze e pagamenti già creati
                                for sid in scad_ids:
                                    try: supabase.table("scadenze").delete().eq("id", sid).execute()
                                    except: pass
                                for pid in pag_ids:
                                    if pid is not None:
                                        try: supabase.table("pagamenti").delete().eq("id", pid).execute()
                                        except: pass
                                st.error(f"Errore durante la registrazione: {e}")
                    else:
                        st.error("Seleziona un fornitore e inserisci un importo valido.")

    try:
        res = supabase.table("scadenze").select("*").order("data_scadenza").execute()
        df_scad = pd.DataFrame(res.data)
    except: df_scad = pd.DataFrame()

    if df_scad.empty: st.info("Nessuna scadenza registrata."); return

    df_scad['data_scadenza_dt'] = pd.to_datetime(df_scad['data_scadenza'], errors='coerce')
    df_scad['data_emissione_dt'] = pd.to_datetime(df_scad['data_emissione'], errors='coerce')
    df_scad['data_scadenza_it'] = df_scad['data_scadenza_dt'].dt.strftime('%d/%m/%Y')
    df_scad['data_emissione_it'] = df_scad['data_emissione_dt'].dt.strftime('%d/%m/%Y')
    
    oggi = datetime.date.today()
    df_scad['days_left'] = df_scad['data_scadenza_dt'].apply(lambda x: (x.date() - oggi).days if pd.notnull(x) else 9999)

    df_imminenti = df_scad[(df_scad['stato'] == 'Da Pagare') & (df_scad['days_left'] <= 15)].copy()
    if not df_imminenti.empty:
        st.warning("⚠️ **Attenzione: Scadenze Imminenti (entro 15 giorni)**")
        for _, r in df_imminenti.iterrows():
            giorni_str = "Oggi" if r['days_left'] == 0 else f"tra {r['days_left']} giorni"
            if r['days_left'] < 0: giorni_str = f"SCADUTA da {abs(r['days_left'])} giorni"
            st.markdown(f"- **{r['beneficiario']}** ({r['tipo']}): **€ {r['importo']:,.2f}** in scadenza il **{r['data_scadenza_it']}** ({giorni_str}) - {r['note'] or ''}")
        st.divider()

    st.subheader("Elenco Scadenze")
    filtro_stato = st.radio("Filtra per stato:", ["Da Pagare", "Pagato", "Tutti"], horizontal=True)
    df_vis = df_scad[df_scad['stato'] == filtro_stato] if filtro_stato != "Tutti" else df_scad

    if df_vis.empty: st.info(f"Nessuna scadenza con stato '{filtro_stato}'.")
    else:
        for index, row in df_vis.iterrows():
            col_dati, col_paga, col_elimina = st.columns([7, 1.5, 1.5])
            
            with col_dati:
                testo = f"**{row['data_scadenza_it']}** | {row['tipo']} | **{row['beneficiario']}** | € {row['importo']:,.2f} | {row['note'] or ''}"
                if row['stato'] == 'Pagato': st.info(f"✅ {testo} (Pagato)")
                else:
                    giorni = row['days_left']
                    if giorni > 30: st.success(f"🟢 {testo} (tra {giorni} gg)")
                    elif giorni >= 7: st.warning(f"🟡 {testo} (tra {giorni} gg)")
                    else:
                        if giorni < 0: st.error(f"🔴 {testo} (SCADUTA da {abs(giorni)} gg)")
                        elif giorni == 0: st.error(f"🔴 {testo} (SCADE OGGI)")
                        else: st.error(f"🔴 {testo} (tra {giorni} gg)")
                            
            if not st.session_state.is_viewer:
                with col_paga:
                    if row['stato'] == 'Da Pagare':
                        if st.button("✅ Segna come Pagato", key=f"pay_{row['id']}", use_container_width=True):
                            st.session_state.scadenza_da_pagare = row.to_dict()
                            st.rerun()
                with col_elimina:
                    if st.button("🗑️ Elimina", key=f"del_scad_{row['id']}", use_container_width=True):
                        pag_rif_id = row.get('pagamento_rif_id')
                        if pag_rif_id is not None and pd.notnull(pag_rif_id):
                            try:
                                supabase.table("pagamenti").delete().eq("id", int(pag_rif_id)).execute()
                            except Exception as e:
                                st.warning(f"Pagamento collegato non rimosso: {e}")
                        supabase.table("scadenze").delete().eq("id", row['id']).execute()
                        st.success("Scadenza eliminata!")
                        st.rerun()

    if not st.session_state.is_viewer and 'scadenza_da_pagare' in st.session_state and st.session_state.scadenza_da_pagare:
        scad = st.session_state.scadenza_da_pagare
        st.divider()
        st.subheader(f"Conferma Pagamento per {scad['beneficiario']}")
        st.write(f"Importo: **€ {scad['importo']:,.2f}** - Tipo: {scad['tipo']}")
        
        if scad['categoria_beneficiario'] == 'Operaio': st.info("Nota: per gli operai, il pagamento verrà imputato al cantiere scelto senza ripartizione automatica.")
             
        with st.form("form_conferma_pagamento"):
            cantiere_scelta = st.selectbox("Imputa al Cantiere (opzionale)", [("Nessuno", 0)] + opzioni_cantieri, format_func=lambda x: x[0])
            conferma = st.form_submit_button("Conferma e Registra Pagamento", type="primary")
            
            if conferma:
                cid = cantiere_scelta[1] if cantiere_scelta[1] != 0 else None
                data_pag = datetime.date.today().strftime('%Y-%m-%d')
                
                pag_rif = scad.get('pagamento_rif_id')
                
                if not pag_rif or pd.isnull(pag_rif):
                    dati_pag = {
                        "data": data_pag,
                        "tipo": scad['categoria_beneficiario'],
                        "riferimento": scad['beneficiario'],
                        "importo": scad['importo'],
                        "descrizione": f"Pagato tramite scadenza: {scad['tipo']} - {scad['note'] or ''}"
                    }
                    if cid: dati_pag["cantiere_id"] = cid
                    supabase.table("pagamenti").insert(dati_pag).execute()
                else:
                    # Pagamento già creato con la scadenza: aggiorno solo il cantiere se selezionato
                    if cid:
                        try:
                            supabase.table("pagamenti").update({"cantiere_id": cid}).eq("id", int(pag_rif)).execute()
                        except: pass

                supabase.table("scadenze").update({"stato": "Pagato"}).eq("id", scad['id']).execute()
                
                st.session_state.scadenza_da_pagare = None
                st.success("Scadenza saldata con successo!")
                st.rerun()
                
        if st.button("Annulla"):
            st.session_state.scadenza_da_pagare = None; st.rerun()

def page_avanzamento():
    torna_alla_home()
    st.title("📈 Avanzamento Lavori")
    try:
        res_cant = supabase.table("preventivi").select("*").eq("stato", "Attivo").execute()
        df = pd.DataFrame(res_cant.data)
        if df.empty: st.info("Nessun cantiere attivo."); return
        res_inc = supabase.table("incassi").select("cantiere_id, imponibile").execute()
        df_inc = pd.DataFrame(res_inc.data)
        incassi_dict = df_inc.groupby('cantiere_id')['imponibile'].sum().to_dict() if not df_inc.empty else {}
        df['Totale_Incassato'] = df['id'].apply(lambda x: float(incassi_dict.get(x, 0)))
        df['Percentuale'] = df.apply(lambda row: (row['Totale_Incassato'] / row['importo_contratto'] * 100) if row['importo_contratto'] > 0 else 0, axis=1)
        df_visual = df.copy()
        df_visual['importo_contratto'] = df_visual['importo_contratto'].apply(lambda x: f"€ {x:,.2f}")
        df_visual['Totale_Incassato'] = df_visual['Totale_Incassato'].apply(lambda x: f"€ {x:,.2f}")
        df_visual['Percentuale'] = df_visual['Percentuale'].apply(lambda x: f"{x:.1f}%")
        st.dataframe(df_visual[['indirizzo', 'importo_contratto', 'Totale_Incassato', 'Percentuale']].rename(columns={'indirizzo':'Cantiere', 'importo_contratto':'Contratto'}), use_container_width=True)
        st.divider()
        for _, row in df.iterrows():
            perc = (row['Totale_Incassato'] / row['importo_contratto'] * 100) if row['importo_contratto'] > 0 else 0
            st.markdown(f"**{row['indirizzo']}** - {perc:.1f}%"); st.progress(min(perc / 100, 1.0))
    except Exception as e: st.error(f"Errore: {e}")

def page_bilanci():
    torna_alla_home()
    st.title("⚖️ Bilanci per Cantiere")
    
    try: df_cantieri = get_cantieri()
    except: df_cantieri = pd.DataFrame()

    with st.expander("🔍 Filtri", expanded=True):
        col1, col2, col3, col4 = st.columns([1, 1, 1.5, 1])
        data_inizio = col1.date_input("Dal", value=datetime.date.today().replace(month=1, day=1), format="DD/MM/YYYY", key="bil_data_inizio")
        data_fine = col2.date_input("Al", value=datetime.date.today(), format="DD/MM/YYYY", key="bil_data_fine")
        
        opzioni_cantieri = ["Tutti i cantieri"] + [f"{row['id']} - {row['indirizzo']}" for _, row in df_cantieri.iterrows()] if not df_cantieri.empty else ["Tutti i cantieri"]
        filtro_cantiere = col3.selectbox("Filtra per Cantiere", opzioni_cantieri, key="bil_cantiere_sel")
        
        includi_esterne = col4.checkbox("Includi operai esterni", value=True, key="bil_includi_esterne")
        
    if data_inizio > data_fine: st.error("La data 'Dal' non può essere successiva alla data 'Al'."); return
    
    try:
        # 1. Calcoliamo la quota amministrativa globale del periodo
        ripartizione = calcola_quote_amministrative(str(data_inizio), str(data_fine), includi_esterne)
        quote_amm, tot_amm, tot_amm_ripartito, tot_ore, ore_per_cantiere = ripartizione['quote'], ripartizione['tot_amm'], ripartizione['tot_amm_ripartito'], ripartizione['tot_ore'], ripartizione['ore_per_cantiere']
        
        # 2. Estraiamo i dati applicando il filtro cantiere se presente
        q_prev = supabase.table("preventivi").select("id, indirizzo, stato")
        if filtro_cantiere != "Tutti i cantieri":
            cid_filtro = int(filtro_cantiere.split(" - ")[0])
            q_prev = q_prev.eq("id", cid_filtro)
        res_prev = q_prev.execute()
        df_cantieri_bil = pd.DataFrame(res_prev.data)
        
        q_inc = supabase.table("incassi").select("cantiere_id, imponibile").gte("data", str(data_inizio)).lte("data", str(data_fine))
        q_man = supabase.table("costo_manodopera").select("cantiere_id, totale").gte("data", str(data_inizio)).lte("data", str(data_fine))
        q_mat = supabase.table("costo_materiali").select("cantiere_id, imponibile").gte("data", str(data_inizio)).lte("data", str(data_fine))
        
        if filtro_cantiere != "Tutti i cantieri":
            q_inc = q_inc.eq("cantiere_id", cid_filtro)
            q_man = q_man.eq("cantiere_id", cid_filtro)
            q_mat = q_mat.eq("cantiere_id", cid_filtro)
            
        res_inc = q_inc.execute()
        res_man = q_man.execute()
        res_mat = q_mat.execute()
        
        inc_dict = pd.DataFrame(res_inc.data).groupby('cantiere_id')['imponibile'].sum().to_dict() if res_inc.data else {}
        man_dict = pd.DataFrame(res_man.data).groupby('cantiere_id')['totale'].sum().to_dict() if res_man.data else {}
        mat_dict = pd.DataFrame(res_mat.data).groupby('cantiere_id')['imponibile'].sum().to_dict() if res_mat.data else {}
        
        righe = []
        for _, cant in df_cantieri_bil.iterrows():
            cid = int(cant['id'])
            inc = float(inc_dict.get(cid, 0)); pers = float(man_dict.get(cid, 0)); mat = float(mat_dict.get(cid, 0))
            quota = float(quote_amm.get(cid, 0)); ore = float(ore_per_cantiere.get(cid, 0))
            
            if inc == 0 and pers == 0 and mat == 0 and quota == 0 and ore == 0: continue
            costi_totali = pers + mat + quota; bilancio = inc - costi_totali
            
            righe.append({'Cantiere': cant['indirizzo'], 'Stato': cant['stato'], 'Ore': ore, 'Incassi': inc, 'Costi Personale': pers, 'Costi Materiali': mat, 'Quota Amm.': quota, 'Costi Totali': costi_totali, 'Bilancio': bilancio, 'Margine %': (bilancio / inc * 100) if inc > 0 else 0})
        
        if not righe: st.info("Nessun cantiere con movimenti per questo filtro."); return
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
        
        # --- GRAFICO ANDAMENTO ECONOMICO (FILTRATO) ---
        st.subheader("📈 Andamento Economico nel Periodo Selezionato")
        try:
            q_inc_graf = supabase.table("incassi").select("data, imponibile").gte("data", str(data_inizio)).lte("data", str(data_fine))
            q_man_graf = supabase.table("costo_manodopera").select("data, totale").gte("data", str(data_inizio)).lte("data", str(data_fine))
            q_mat_graf = supabase.table("costo_materiali").select("data, imponibile").gte("data", str(data_inizio)).lte("data", str(data_fine))
            
            if filtro_cantiere != "Tutti i cantieri":
                q_inc_graf = q_inc_graf.eq("cantiere_id", cid_filtro)
                q_man_graf = q_man_graf.eq("cantiere_id", cid_filtro)
                q_mat_graf = q_mat_graf.eq("cantiere_id", cid_filtro)
                
            res_inc_graf = q_inc_graf.execute()
            res_man_graf = q_man_graf.execute()
            res_mat_graf = q_mat_graf.execute()
            
            all_movs = []
            if res_inc_graf.data: all_movs.extend([{'data': r['data'], 'totale': r['imponibile'], 'Tipo': 'Incasso'} for r in res_inc_graf.data])
            if res_man_graf.data: all_movs.extend([{'data': r['data'], 'totale': r['totale'], 'Tipo': 'Costo'} for r in res_man_graf.data])
            if res_mat_graf.data: all_movs.extend([{'data': r['data'], 'totale': r['imponibile'], 'Tipo': 'Costo'} for r in res_mat_graf.data])
            
            # Se stiamo guardando un cantiere specifico, non includiamo i costi amministrativi generici nel grafico (non hanno un cantiere di riferimento)
            if filtro_cantiere == "Tutti i cantieri":
                res_amm_graf = supabase.table("costo_amministrativo").select("data, importo").gte("data", str(data_inizio)).lte("data", str(data_fine)).execute()
                if res_amm_graf.data: all_movs.extend([{'data': r['data'], 'totale': r['importo'], 'Tipo': 'Costo'} for r in res_amm_graf.data])
            
            if not all_movs:
                st.info("Nessun dato disponibile per il grafico in questo periodo.")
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
        except Exception as e: st.error(f"Errore nel grafico economico: {e}")

        st.divider()
        st.subheader("📈 Bilancio per Cantiere (grafico)")
        fig2, ax2 = plt.subplots(figsize=(10, max(3, len(df_bilancio) * 0.5)))
        bars = ax2.barh(df_bilancio['Cantiere'], df_bilancio['Bilancio'], color=['#27AE60' if b >= 0 else '#E74C3C' for b in df_bilancio['Bilancio']])
        ax2.axvline(0, color='black', linewidth=0.8); ax2.grid(True, axis='x', linestyle='--', alpha=0.5)
        for bar, val in zip(bars, df_bilancio['Bilancio']):
            ax2.text(val + (5 if val >= 0 else -5), bar.get_y() + bar.get_height()/2, f"€ {val:,.0f}", va='center', ha='left' if val >= 0 else 'right', fontsize=8)
        max_v, min_v = max(df_bilancio['Bilancio']), min(df_bilancio['Bilancio']); margine = (max_v - min_v) * 0.15 if (max_v - min_v) > 0 else 100
        ax2.set_xlim(min_v - margine, max_v + margine); plt.tight_layout(); st.pyplot(fig2)
        
        st.divider()
        st.subheader("📄 Esporta Bilancio in PDF")
        if st.button("📄 Genera PDF Bilancio", type="primary", key="btn_export_bilanci_pdf"):
            try:
                img_buffer = io.BytesIO()
                fig2.savefig(img_buffer, format='png', bbox_inches='tight', dpi=150)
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

def page_stampe():
    torna_alla_home()
    st.title("🖨️ Stampe e Report Personalizzati")
    
    tab1, tab2, tab3, tab4, tab5, tab6, tab7 = st.tabs([
        "📄 Costi per Cantiere", "💸 Pagamenti",
        "⚖️ Liquidità Cantiere", "💰 Incassi", "📅 Scadenze",
        "📋 Registro Generale Costi", "📑 Estratti Conto"
    ])
    
    try: df_cantieri = get_cantieri()
    except: df_cantieri = pd.DataFrame()

    opzioni_cantieri = [("Tutti", 0)] + [(row['indirizzo'], row['id']) for _, row in df_cantieri.iterrows()] if not df_cantieri.empty else [("Tutti", 0)]
    cant_map = {r['id']: r['indirizzo'] for r in df_cantieri.to_dict('records')} if not df_cantieri.empty else {}
    
    # --- TAB 1: COSTI PER CANTIERE ---
    with tab1:
        st.subheader("Genera Report Costi per Cantiere")
        st.write("Riepilogo dei costi accertati nel periodo. Verifica l'anteprima prima di generare il PDF.")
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
                
                if not report_data:
                    st.warning("Nessun dato trovato con i filtri selezionati.")
                else:
                    df_rep = pd.DataFrame(report_data).sort_values("Data").reset_index(drop=True)
                    
                    st.markdown("### 🔍 Anteprima Risultati")
                    st.caption("Verifica i dati filtrati prima di generare il PDF o l'Excel.")
                    
                    n_movimenti = len(df_rep)
                    prev_operai = float(df_rep[df_rep['Tipo'] == 'Operai']['Importo'].sum())
                    prev_materiali = float(df_rep[df_rep['Tipo'] == 'Materiale']['Importo'].sum())
                    prev_amm = float(tot_report) - prev_operai - prev_materiali
                    
                    cm1, cm2 = st.columns(2)
                    cm1.metric("N° Movimenti", f"{n_movimenti}")
                    cm2.metric("Totale Generale", f"€ {tot_report:,.2f}")
                    
                    cm3, cm4, cm5 = st.columns(3)
                    cm3.metric("Operai", f"€ {prev_operai:,.2f}")
                    cm4.metric("Materiali", f"€ {prev_materiali:,.2f}")
                    cm5.metric("Amministrativi", f"€ {prev_amm:,.2f}")
                    
                    df_prev_vis = df_rep.copy()
                    df_prev_vis['Data_it'] = df_prev_vis['Data'].apply(formatta_data_italiana)
                    df_prev_vis = df_prev_vis[['Tipo', 'Data_it', 'Cantiere', 'Descrizione', 'Importo']].copy()
                    df_prev_vis.columns = ['Tipo', 'Data', 'Cantiere', 'Descrizione', 'Importo (€)']
                    
                    st.dataframe(
                        df_prev_vis.style.format({'Importo (€)': '€ {:,.2f}'}),
                        use_container_width=True,
                        height=min(500, 35 * (len(df_prev_vis) + 1) + 40)
                    )
                    
                    st.divider()
                    
                    col_btn1, col_btn2 = st.columns(2)
                    btn_pdf = col_btn1.button("🖨️ Genera PDF Cantiere", type="primary", use_container_width=True, key="st_btn_pdf_cantiere")
                    btn_excel = col_btn2.button("📊 Genera Excel Cantiere", type="secondary", use_container_width=True, key="st_btn_xl_cantiere")
                    
                    if btn_pdf:
                        filename = f"Report_Cantiere_{datetime.date.today()}.pdf"
                        doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                        elements = []
                        styles = getSampleStyleSheet()
                        style_cell = ParagraphStyle('cell_style', parent=styles['Normal'], fontSize=7, leading=9, alignment=0)
                        style_num = ParagraphStyle('num_style', parent=styles['Normal'], fontSize=7, leading=9, alignment=2)
                        
                        def intestazione_pagina(canvas, doc):
                            canvas.saveState()
                            canvas.setFont('Helvetica', 8); canvas.setFillColor(colors.grey)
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
                    if btn_excel:
                        scarica_excel(df_rep, f"Report_Cantiere_{datetime.date.today()}.xlsx", "xl_cantiere", "Costi")
                        st.success(f"Excel generato con successo!")
            except Exception as e: st.error(f"Errore: {e}")

    # --- TAB 2: PAGAMENTI ---
    with tab2:
        st.subheader("Genera Report Pagamenti")
        st.write("Riepilogo dei pagamenti per destinatario (operaio, fornitore, categoria amministrativa). Per il dettaglio cronologico usa gli 'Estratti Conto'.")
        
        with st.container():
            col_p1, col_p2 = st.columns(2)
            p_data_ini = col_p1.date_input("Periodo Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="p_st_data_ini")
            p_data_fin = col_p2.date_input("Periodo Al", value=datetime.date.today(), format="DD/MM/YYYY", key="p_st_data_fin")
            col_p3, col_p4 = st.columns(2)
            p_tipo = col_p3.selectbox("Categoria Pagamento", ["Tutti", "Operai", "Fornitori", "Amministrativi"], key="p_st_tipo")
            
            filtro_specifico = "Tutti"
            cantiere_filtro = 0
            cantiere_label = "Tutti"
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
                cantiere_label = cantiere_filtro_nome[0]
            elif p_tipo == "Amministrativi":
                try: lista_cat = ["Tutte le categorie"] + [c['nome'] for c in supabase.table("categorie_amministrative").select("nome").execute().data]
                except: lista_cat = ["Tutte le categorie"]
                filtro_specifico = col_p4.selectbox("Seleziona Categoria", lista_cat, key="p_st_sel_cat")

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
                
                if df_pag.empty:
                    st.warning("Nessun pagamento trovato con i filtri selezionati.")
                else:
                    ordine_tipi = {'Operaio': 0, 'Fornitore': 1, 'Amministrativo': 2}
                    
                    df_rie = df_pag.groupby(['tipo', 'riferimento']).agg(
                        N_Pagamenti=('importo', 'count'),
                        Totale=('importo', 'sum')
                    ).reset_index()
                    df_rie['_ordine'] = df_rie['tipo'].map(ordine_tipi).fillna(99)
                    df_rie = df_rie.sort_values(['_ordine', 'Totale'], ascending=[True, False]).drop('_ordine', axis=1).reset_index(drop=True)
                    
                    tot_per_tipo = df_pag.groupby('tipo')['importo'].sum().to_dict()
                    n_per_tipo = df_pag.groupby('tipo')['importo'].count().to_dict()
                    tot_op = float(tot_per_tipo.get('Operaio', 0.0))
                    tot_forn = float(tot_per_tipo.get('Fornitore', 0.0))
                    tot_amm = float(tot_per_tipo.get('Amministrativo', 0.0))
                    tot_gen = float(df_pag['importo'].sum())
                    n_pag_gen = len(df_pag)
                    
                    st.markdown("### 🔍 Anteprima Risultati")
                    st.caption("Riepilogo dei pagamenti per destinatario. Verifica i dati prima di generare il PDF.")
                    
                    if p_tipo == "Tutti":
                        cm1, cm2 = st.columns(2)
                        cm1.metric("N° Pagamenti", f"{n_pag_gen}")
                        cm2.metric("Totale Generale", f"€ {tot_gen:,.2f}")
                        cm3, cm4, cm5 = st.columns(3)
                        cm3.metric("Operai", f"€ {tot_op:,.2f}")
                        cm4.metric("Fornitori", f"€ {tot_forn:,.2f}")
                        cm5.metric("Amministrativi", f"€ {tot_amm:,.2f}")
                    else:
                        cm1, cm2 = st.columns(2)
                        cm1.metric("N° Pagamenti", f"{n_pag_gen}")
                        cm2.metric("Totale Generale", f"€ {tot_gen:,.2f}")
                    
                    df_prev_vis = df_rie.copy()
                    df_prev_vis.columns = ['Tipo', 'Destinatario', 'N° Pagamenti', 'Totale (€)']
                    
                    st.dataframe(
                        df_prev_vis.style.format({
                            'N° Pagamenti': '{:,.0f}',
                            'Totale (€)': '€ {:,.2f}'
                        }),
                        use_container_width=True,
                        height=min(500, 35 * (len(df_prev_vis) + 1) + 40)
                    )
                    
                    st.divider()
                    
                    col_btn1, col_btn2 = st.columns(2)
                    btn_pdf_pag = col_btn1.button("💸 Genera PDF Pagamenti", type="primary", use_container_width=True)
                    btn_excel_pag = col_btn2.button("📊 Genera Excel Pagamenti", type="secondary", use_container_width=True)
                    
                    label_tipo = {
                        'Operaio': 'Totale Operai',
                        'Fornitore': 'Totale Fornitori',
                        'Amministrativo': 'Totale Amministrativi'
                    }
                    tipi_presenti = sorted(df_rie['tipo'].unique().tolist(), key=lambda x: ordine_tipi.get(x, 99))
                    
                    if btn_pdf_pag:
                        try:
                            filename = f"Report_Pagamenti_{datetime.date.today()}.pdf"
                            doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                            elements = []
                            styles = getSampleStyleSheet()
                            style_cell = ParagraphStyle('cell_style', parent=styles['Normal'], fontSize=8, leading=10, alignment=0)
                            style_num = ParagraphStyle('num_style', parent=styles['Normal'], fontSize=8, leading=10, alignment=2)
                            
                            def intestazione_pagina_pagamenti(canvas, doc):
                                canvas.saveState(); canvas.setFont('Helvetica', 8); canvas.setFillColor(colors.grey)
                                filtro_txt = f"{p_tipo} - {filtro_specifico}"
                                if cantiere_filtro != 0: filtro_txt += f" - Cantiere: {cantiere_label}"
                                canvas.drawString(30, 20, f"Report Pagamenti dal {formatta_data_italiana(p_data_ini)} al {formatta_data_italiana(p_data_fin)} | {filtro_txt} | Pagina {doc.page}")
                                canvas.restoreState()

                            elements.append(Paragraph("Report Pagamenti", styles['Title']))
                            filtro_header = f"Filtro: {p_tipo} - {filtro_specifico}"
                            if cantiere_filtro != 0: filtro_header += f" | Cantiere: {cantiere_label}"
                            elements.append(Paragraph(filtro_header, styles['Normal']))
                            elements.append(Spacer(1, 12))
                            
                            data_rows = [["Tipo", "Destinatario", "N° Pagamenti", "Totale (€)"]]
                            style_cmds = [
                                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#2C3E50")),
                                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                                ('FONTSIZE', (0, 0), (-1, 0), 9),
                                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7"))
                            ]
                            
                            for tipo_corrente in tipi_presenti:
                                df_t = df_rie[df_rie['tipo'] == tipo_corrente]
                                for _, r in df_t.iterrows():
                                    data_rows.append([
                                        Paragraph(str(r['tipo']), style_cell),
                                        Paragraph(str(r['riferimento']), style_cell),
                                        Paragraph(f"{int(r['N_Pagamenti'])}", style_num),
                                        Paragraph(f"{r['Totale']:,.2f}", style_num)
                                    ])
                                
                                if p_tipo == "Tutti":
                                    label_cat = label_tipo.get(tipo_corrente, f'Totale {tipo_corrente}')
                                    n_cat = int(n_per_tipo.get(tipo_corrente, 0))
                                    tot_cat = float(tot_per_tipo.get(tipo_corrente, 0.0))
                                    data_rows.append([label_cat, "", f"{n_cat}", f"€ {tot_cat:,.2f}"])
                                    idx = len(data_rows) - 1
                                    style_cmds.append(('BACKGROUND', (0, idx), (-1, idx), colors.HexColor("#EAECEE")))
                                    style_cmds.append(('FONTNAME', (0, idx), (-1, idx), 'Helvetica-Bold'))
                            
                            if p_tipo == "Tutti":
                                data_rows.append(["", "", "", ""])
                            
                            data_rows.append(["TOTALE GENERALE", "", f"{n_pag_gen}", f"€ {tot_gen:,.2f}"])
                            grand_idx = len(data_rows) - 1
                            style_cmds.append(('BACKGROUND', (0, grand_idx), (-1, grand_idx), colors.HexColor("#D5F4E6")))
                            style_cmds.append(('FONTNAME', (0, grand_idx), (-1, grand_idx), 'Helvetica-Bold'))
                            
                            t = Table(data_rows, colWidths=[140, 260, 100, 110], repeatRows=1)
                            t.setStyle(TableStyle(style_cmds))
                            elements.append(t)
                            doc.build(elements, onFirstPage=intestazione_pagina_pagamenti, onLaterPages=intestazione_pagina_pagamenti)
                            st.success("PDF generato!")
                            with open(filename, "rb") as f: st.download_button("⬇️ Scarica il PDF Pagamenti", data=f, file_name=filename, mime="application/pdf", key="dl_pdf_pagamenti")
                        except Exception as e:
                            st.error(f"Errore PDF: {e}")
                    
                    if btn_excel_pag:
                        try:
                            df_excel_pag = df_rie.copy()
                            df_excel_pag.columns = ['Tipo', 'Destinatario', 'N° Pagamenti', 'Totale (€)']
                            
                            righe_agg = []
                            if p_tipo == "Tutti":
                                for tipo_corrente in tipi_presenti:
                                    label_cat = label_tipo.get(tipo_corrente, f'Totale {tipo_corrente}')
                                    righe_agg.append({
                                        'Tipo': label_cat,
                                        'Destinatario': '',
                                        'N° Pagamenti': int(n_per_tipo.get(tipo_corrente, 0)),
                                        'Totale (€)': float(tot_per_tipo.get(tipo_corrente, 0.0))
                                    })
                            righe_agg.append({
                                'Tipo': 'TOTALE GENERALE',
                                'Destinatario': '',
                                'N° Pagamenti': n_pag_gen,
                                'Totale (€)': tot_gen
                            })
                            
                            df_excel_pag = pd.concat([df_excel_pag, pd.DataFrame(righe_agg)], ignore_index=True)
                            scarica_excel(df_excel_pag, f"Report_Pagamenti_{datetime.date.today()}.xlsx", "xl_pagamenti", "Pagamenti")
                            st.success("Excel generato con successo!")
                        except Exception as e:
                            st.error(f"Errore Excel: {e}")
            except Exception as e:
                st.error(f"Errore: {e}")

    # --- TAB 3: LIQUIDITÀ CANTIERE ---
    with tab3:
        st.subheader("Riepilogo Liquidità per Cantiere")
        st.write("Riepilogo di costi accertati, pagamenti effettuati e saldo per il cantiere selezionato. Verifica l'anteprima prima di generare il PDF.")
        with st.container():
            col_l1, col_l2 = st.columns(2)
            l_data_ini = col_l1.date_input("Periodo Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="l_data_ini")
            l_data_fin = col_l2.date_input("Periodo Al", value=datetime.date.today(), format="DD/MM/YYYY", key="l_data_fin")
            l_cantiere_nome = st.selectbox("Seleziona Cantiere", opzioni_cantieri[1:], format_func=lambda x: x[0], key="l_cantiere_sel")
            
            if l_cantiere_nome is None:
                st.warning("Seleziona un cantiere.")
            else:
                try:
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
                    
                    st.markdown("### 🔍 Anteprima Risultati")
                    st.caption("Verifica i totali prima di generare il PDF.")
                    
                    cm1, cm2, cm3 = st.columns(3)
                    cm1.metric("Totale Costi", f"€ {tot_costi:,.2f}")
                    cm2.metric("Totale Pagato", f"€ {tot_pag:,.2f}")
                    if saldo > 0.01:
                        cm3.metric("⚠️ Saldo da Pagare", f"€ {saldo:,.2f}")
                    elif saldo < -0.01:
                        cm3.metric("A Credito", f"€ {abs(saldo):,.2f}")
                    else:
                        cm3.metric("Saldo", "In pari")
                    
                    col_prev1, col_prev2 = st.columns(2)
                    with col_prev1:
                        st.markdown("**1. Costi Accertati nel Periodo**")
                        df_costi_prev = pd.DataFrame({
                            "Voce": ["Costo Manodopera", "Costo Materiali", "Quota Costi Amm.", "TOTALE COSTI"],
                            "Importo (€)": [tot_man, tot_mat, quota_amm, tot_costi]
                        })
                        st.dataframe(df_costi_prev.style.format({'Importo (€)': '€ {:,.2f}'}), use_container_width=True, hide_index=True)
                    with col_prev2:
                        st.markdown("**2. Pagamenti Effettuati nel Periodo**")
                        df_pag_prev = pd.DataFrame({
                            "Voce": ["Pagamenti a Operai", "Pagamenti a Fornitori", "Pagamenti Amministrativi", "TOTALE PAGATO"],
                            "Importo (€)": [tot_pag_man, tot_pag_mat, tot_pag_amm, tot_pag]
                        })
                        st.dataframe(df_pag_prev.style.format({'Importo (€)': '€ {:,.2f}'}), use_container_width=True, hide_index=True)
                    
                    st.divider()
                    
                    col_btn1, col_btn2 = st.columns(2)
                    btn_pdf_liq = col_btn1.button("⚖️ Genera PDF Liquidità", type="primary", use_container_width=True, key="st_btn_pdf_liq")
                    btn_excel_liq = col_btn2.button("📊 Genera Excel Liquidità", type="secondary", use_container_width=True, key="st_btn_xl_liq")
                    
                    if btn_pdf_liq:
                        filename = f"Liquidita_Cantiere_{datetime.date.today()}.pdf"
                        doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                        elements = []
                        styles = getSampleStyleSheet()
                        def intestazione_pagina_liq(canvas, doc):
                            canvas.saveState(); canvas.setFont('Helvetica', 8); canvas.setFillColor(colors.grey)
                            canvas.drawString(30, 20, f"Liquidità Cantiere: {l_cantiere_nome[0]} | Dal {formatta_data_italiana(l_data_ini)} al {formatta_data_italiana(l_data_fin)} | Pagina {doc.page}")
                            canvas.restoreState()

                        elements.append(Paragraph(f"Riepilogo Liquidità Cantiere: {l_cantiere_nome[0]}", styles['Title']))
                        elements.append(Spacer(1, 12))
                        elements.append(Paragraph("<b>1. Costi Accertati nel Periodo</b>", styles['Heading3']))
                        costi_rows = [["Costo Manodopera", f"€ {tot_man:,.2f}"], ["Costo Materiali", f"€ {tot_mat:,.2f}"], ["Quota Costi Amministrativi", f"€ {quota_amm:,.2f}"], ["TOTALE COSTI", f"€ {tot_costi:,.2f}"]]
                        t_costi = Table(costi_rows, colWidths=[220, 100])
                        t_costi.setStyle(TableStyle([('ALIGN', (0, 0), (-1, -1), 'LEFT'), ('ALIGN', (1, 0), (1, -1), 'RIGHT'), ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'), ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#ECF0F1")), ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7"))]))
                        elements.append(t_costi)
                        elements.append(Spacer(1, 20))
                        
                        elements.append(Paragraph("<b>2. Pagamenti Effettuati nel Periodo (su questo cantiere)</b>", styles['Heading3']))
                        pag_rows = [["Pagamenti a Operai", f"€ {tot_pag_man:,.2f}"], ["Pagamenti a Fornitori", f"€ {tot_pag_mat:,.2f}"], ["Pagamenti Amministrativi", f"€ {tot_pag_amm:,.2f}"], ["TOTALE PAGATO", f"€ {tot_pag:,.2f}"]]
                        t_pag = Table(pag_rows, colWidths=[220, 100])
                        t_pag.setStyle(TableStyle([('ALIGN', (0, 0), (-1, -1), 'LEFT'), ('ALIGN', (1, 0), (1, -1), 'RIGHT'), ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'), ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#ECF0F1")), ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7"))]))
                        elements.append(t_pag)
                        elements.append(Spacer(1, 20))
                        
                        elements.append(Paragraph("<b>3. Situazione Finale</b>", styles['Heading3']))
                        saldo_color = colors.HexColor("#FADBD8") if saldo > 0 else colors.HexColor("#D5F4E6")
                        style_saldo_num = ParagraphStyle('saldo_num', parent=styles['Normal'], fontSize=12, leading=14, fontName='Helvetica-Bold', alignment=2)
                        style_saldo_txt = ParagraphStyle('saldo_txt', parent=styles['Normal'], fontSize=12, leading=14, fontName='Helvetica-Bold', alignment=0)
                        saldo_rows = [[Paragraph("SALDO DA PAGARE (Costi - Pagamenti)", style_saldo_txt), Paragraph(f"€ {saldo:,.2f}", style_saldo_num)]]
                        t_saldo = Table(saldo_rows, colWidths=[200, 120])
                        t_saldo.setStyle(TableStyle([('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('BACKGROUND', (0, 0), (-1, -1), saldo_color), ('GRID', (0, 0), (-1, -1), 1, colors.black), ('TOPPADDING', (0, 0), (-1, -1), 10), ('BOTTOMPADDING', (0, 0), (-1, -1), 10)]))
                        elements.append(t_saldo)
                        
                        doc.build(elements, onFirstPage=intestazione_pagina_liq, onLaterPages=intestazione_pagina_liq)
                        st.success(f"PDF generato con successo!")
                        with open(filename, "rb") as f: st.download_button("⬇️ Scarica il PDF Liquidità", data=f, file_name=filename, mime="application/pdf", key="dl_pdf_liq")
                    
                    if btn_excel_liq:
                        riepilogo_xl = pd.DataFrame({
                            "Voce": ["Costo Manodopera", "Costo Materiali", "Quota Amm.", "TOTALE COSTI", "Pagamenti Operai", "Pagamenti Fornitori", "Pagamenti Amm.", "TOTALE PAGATO", "SALDO DA PAGARE"],
                            "Importo": [tot_man, tot_mat, quota_amm, tot_costi, tot_pag_man, tot_pag_mat, tot_pag_amm, tot_pag, saldo]
                        })
                        scarica_excel(riepilogo_xl, f"Liquidita_Cantiere_{datetime.date.today()}.xlsx", "xl_liq", "Liquidità")
                        st.success(f"Excel generato con successo!")
                except Exception as e:
                    st.error(f"Errore: {e}")

    # --- TAB 4: INCASSI ---
    with tab4:
        st.subheader("Genera Report Incassi")
        st.write("Riepilogo degli incassi (fatture) nel periodo selezionato. Verifica l'anteprima prima di generare il PDF.")
        
        with st.container():
            col_i1, col_i2 = st.columns(2)
            i_data_ini = col_i1.date_input("Periodo Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="i_data_ini")
            i_data_fin = col_i2.date_input("Periodo Al", value=datetime.date.today(), format="DD/MM/YYYY", key="i_data_fin")
            i_cantiere_nome = st.selectbox("Seleziona Cantiere", opzioni_cantieri, format_func=lambda x: x[0], key="i_cantiere_sel")
            
            try:
                query = supabase.table("incassi").select("*").gte("data", str(i_data_ini)).lte("data", str(i_data_fin))
                if i_cantiere_nome[1] != 0: query = query.eq("cantiere_id", i_cantiere_nome[1])
                
                res_inc = query.execute()
                df_inc = pd.DataFrame(res_inc.data)
                
                if df_inc.empty:
                    st.warning("Nessun incasso trovato con i filtri selezionati.")
                else:
                    df_inc['cantiere_id'] = df_inc['cantiere_id'].apply(lambda x: int(x) if pd.notnull(x) and str(x).isdigit() else 0)
                    df_inc['CantiereNome'] = df_inc['cantiere_id'].apply(lambda x: cant_map.get(x, "Generale") if x != 0 else "Generale")
                    df_inc = df_inc.sort_values(by="data").reset_index(drop=True)
                    
                    df_inc['imponibile'] = df_inc['imponibile'].astype(float)
                    df_inc['iva_aliquota'] = df_inc['iva'].astype(float)
                    df_inc['totale'] = df_inc['totale'].astype(float)
                    df_inc['iva_euro'] = df_inc['totale'] - df_inc['imponibile']
                    
                    tot_imp = float(df_inc['imponibile'].sum())
                    tot_iva = float(df_inc['iva_euro'].sum())
                    tot_tot = float(df_inc['totale'].sum())
                    n_fatture = len(df_inc)
                    iva_media = (tot_iva / tot_imp * 100) if tot_imp > 0 else 0.0
                    
                    st.markdown("### 🔍 Anteprima Risultati")
                    st.caption("Verifica i dati filtrati prima di generare il PDF o l'Excel.")
                    
                    col_m1, col_m2 = st.columns(2)
                    col_m1.metric("N° Fatture/Incassi", f"{n_fatture}")
                    col_m2.metric("Totale Generale", f"€ {tot_tot:,.2f}")
                    
                    col_m3, col_m4, col_m5 = st.columns(3)
                    col_m3.metric("Totale Imponibile", f"€ {tot_imp:,.2f}")
                    col_m4.metric("Totale IVA", f"€ {tot_iva:,.2f}")
                    col_m5.metric("IVA Media (ponderata)", f"{iva_media:.1f}%")
                    
                    df_prev = df_inc.copy()
                    df_prev['Data_it'] = df_prev['data'].apply(formatta_data_italiana)
                    df_prev_vis = df_prev[['Data_it', 'CantiereNome', 'fattura', 'imponibile', 'iva_aliquota', 'iva_euro', 'totale']].copy()
                    df_prev_vis.columns = ['Data', 'Cantiere', 'N. Fattura', 'Imponibile (€)', 'IVA (%)', 'IVA (€)', 'Totale (€)']
                    
                    st.dataframe(
                        df_prev_vis.style.format({
                            'Imponibile (€)': '€ {:,.2f}',
                            'IVA (%)': '{:,.1f}',
                            'IVA (€)': '€ {:,.2f}',
                            'Totale (€)': '€ {:,.2f}'
                        }),
                        use_container_width=True,
                        height=min(500, 35 * (len(df_prev_vis) + 1) + 40)
                    )
                    
                    st.divider()
                    
                    col_btn1, col_btn2 = st.columns(2)
                    btn_pdf_inc = col_btn1.button("💰 Genera PDF Incassi", type="primary", use_container_width=True)
                    btn_excel_inc = col_btn2.button("📊 Genera Excel Incassi", type="secondary", use_container_width=True)
                    
                    if btn_pdf_inc:
                        try:
                            filename = f"Report_Incassi_{datetime.date.today()}.pdf"
                            doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                            elements = []
                            styles = getSampleStyleSheet()
                            style_cell = ParagraphStyle('cell_style', parent=styles['Normal'], fontSize=8, leading=10, alignment=0)
                            style_num = ParagraphStyle('num_style', parent=styles['Normal'], fontSize=8, leading=10, alignment=2)
                            
                            def intestazione_pagina_incassi(canvas, doc):
                                canvas.saveState(); canvas.setFont('Helvetica', 8); canvas.setFillColor(colors.grey)
                                canvas.drawString(30, 20, f"Report Incassi dal {formatta_data_italiana(i_data_ini)} al {formatta_data_italiana(i_data_fin)} | Filtro: {i_cantiere_nome[0]} | Pagina {doc.page}")
                                canvas.restoreState()

                            elements.append(Paragraph(f"Report Incassi: {i_cantiere_nome[0]}", styles['Title']))
                            elements.append(Spacer(1, 12))
                            
                            data_rows = [["Data", "Cantiere", "N. Fattura", "Imponibile (€)", "IVA (%)", "IVA (€)", "Totale (€)"]]
                            for _, r in df_inc.iterrows():
                                data_rows.append([
                                    formatta_data_italiana(r['data']),
                                    Paragraph(str(r['CantiereNome']), style_cell),
                                    Paragraph(str(r['fattura']), style_cell),
                                    Paragraph(f"{r['imponibile']:,.2f}", style_num),
                                    Paragraph(f"{r['iva_aliquota']:,.1f}", style_num),
                                    Paragraph(f"{r['iva_euro']:,.2f}", style_num),
                                    Paragraph(f"{r['totale']:,.2f}", style_num)
                                ])
                            
                            data_rows.append([
                                "", "", "TOTALE GENERALE",
                                f"€ {tot_imp:,.2f}",
                                f"{iva_media:,.1f}%",
                                f"€ {tot_iva:,.2f}",
                                f"€ {tot_tot:,.2f}"
                            ])
                            
                            t = Table(data_rows, colWidths=[65, 140, 90, 85, 55, 75, 85], repeatRows=1)
                            t.setStyle(TableStyle([
                                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#2C3E50")),
                                ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                                ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                                ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                                ('BACKGROUND', (0, 1), (-1, -2), colors.HexColor("#F4F6F7")),
                                ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7")),
                                ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
                                ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#D5F4E6"))
                            ]))
                            elements.append(t)
                            doc.build(elements, onFirstPage=intestazione_pagina_incassi, onLaterPages=intestazione_pagina_incassi)
                            st.success("PDF generato con successo!")
                            with open(filename, "rb") as f: st.download_button("⬇️ Scarica il PDF Incassi", data=f, file_name=filename, mime="application/pdf", key="dl_pdf_incassi")
                        except Exception as e:
                            st.error(f"Errore PDF: {e}")
                    
                    if btn_excel_inc:
                        try:
                            df_excel_inc = df_inc.copy()
                            df_excel_inc['data'] = pd.to_datetime(df_excel_inc['data']).dt.strftime('%d/%m/%Y')
                            df_excel_inc = df_excel_inc[['data', 'CantiereNome', 'fattura', 'imponibile', 'iva_aliquota', 'iva_euro', 'totale']].rename(
                                columns={
                                    'data': 'Data',
                                    'CantiereNome': 'Cantiere',
                                    'fattura': 'N. Fattura',
                                    'imponibile': 'Imponibile (€)',
                                    'iva_aliquota': 'IVA (%)',
                                    'iva_euro': 'IVA (€)',
                                    'totale': 'Totale (€)'
                                }
                            )
                            riga_tot = pd.DataFrame([{
                                'Data': '', 'Cantiere': '', 'N. Fattura': 'TOTALE GENERALE',
                                'Imponibile (€)': tot_imp, 'IVA (%)': iva_media,
                                'IVA (€)': tot_iva, 'Totale (€)': tot_tot
                            }])
                            df_excel_inc = pd.concat([df_excel_inc, riga_tot], ignore_index=True)
                            scarica_excel(df_excel_inc, f"Report_Incassi_{datetime.date.today()}.xlsx", "xl_incassi", "Incassi")
                            st.success("Excel generato con successo!")
                        except Exception as e:
                            st.error(f"Errore Excel: {e}")
            except Exception as e:
                st.error(f"Errore: {e}")

    # --- TAB 5: SCADENZE ---
    with tab5:
        st.subheader("Genera Report Scadenze")
        st.write("Riepilogo delle scadenze nel periodo selezionato. Verifica l'anteprima prima di generare il PDF.")
        with st.container():
            col_sc1, col_sc2 = st.columns(2)
            sc_data_ini = col_sc1.date_input("Periodo Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="sc_data_ini")
            sc_data_fin = col_sc2.date_input("Periodo Al", value=datetime.date.today(), format="DD/MM/YYYY", key="sc_data_fin")
            col_sc3, col_sc4 = st.columns(2)
            sc_stato = col_sc3.selectbox("Stato Scadenza", ["Tutti", "Da Pagare", "Pagato"], key="sc_stato_sel")
            sc_tipo = col_sc4.selectbox("Tipo Scadenza", ["Tutti"] + get_metodi_pagamento(), key="sc_tipo_sel")
            
            try:
                query = supabase.table("scadenze").select("*").gte("data_scadenza", str(sc_data_ini)).lte("data_scadenza", str(sc_data_fin))
                if sc_stato != "Tutti": query = query.eq("stato", sc_stato)
                if sc_tipo != "Tutti": query = query.eq("tipo", sc_tipo)
                
                res_scad = query.execute()
                df_scad = pd.DataFrame(res_scad.data)
                
                if df_scad.empty:
                    st.warning("Nessuna scadenza trovata con i filtri selezionati.")
                else:
                    df_scad = df_scad.sort_values(by="data_scadenza").reset_index(drop=True)
                    
                    st.markdown("### 🔍 Anteprima Risultati")
                    st.caption("Verifica i dati filtrati prima di generare il PDF o l'Excel.")
                    
                    tot_imp = float(df_scad['importo'].sum())
                    n_scadenze = len(df_scad)
                    df_da_pagare = df_scad[df_scad['stato'] == 'Da Pagare']
                    df_pagate = df_scad[df_scad['stato'] == 'Pagato']
                    tot_da_pagare = float(df_da_pagare['importo'].sum()) if not df_da_pagare.empty else 0.0
                    tot_pagate = float(df_pagate['importo'].sum()) if not df_pagate.empty else 0.0
                    
                    cm1, cm2 = st.columns(2)
                    cm1.metric("N° Scadenze", f"{n_scadenze}")
                    cm2.metric("Totale Generale", f"€ {tot_imp:,.2f}")
                    
                    cm3, cm4 = st.columns(2)
                    cm3.metric("Da Pagare", f"€ {tot_da_pagare:,.2f}")
                    cm4.metric("Pagato", f"€ {tot_pagate:,.2f}")
                    
                    df_prev_vis = df_scad.copy()
                    df_prev_vis['Data_it'] = df_prev_vis['data_scadenza'].apply(formatta_data_italiana)
                    df_prev_vis = df_prev_vis[['Data_it', 'tipo', 'beneficiario', 'categoria_beneficiario', 'importo', 'stato', 'note']].copy()
                    df_prev_vis.columns = ['Data Scadenza', 'Tipo', 'Beneficiario', 'Categoria', 'Importo (€)', 'Stato', 'Note']
                    
                    st.dataframe(
                        df_prev_vis.style.format({'Importo (€)': '€ {:,.2f}'}),
                        use_container_width=True,
                        height=min(500, 35 * (len(df_prev_vis) + 1) + 40)
                    )
                    
                    st.divider()
                    
                    col_btn1, col_btn2 = st.columns(2)
                    btn_pdf_scad = col_btn1.button("📅 Genera PDF Scadenze", type="primary", use_container_width=True, key="st_btn_pdf_scad")
                    btn_excel_scad = col_btn2.button("📊 Genera Excel Scadenze", type="secondary", use_container_width=True, key="st_btn_xl_scad")
                    
                    if btn_pdf_scad:
                        filename = f"Report_Scadenze_{datetime.date.today()}.pdf"
                        doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                        elements = []
                        styles = getSampleStyleSheet()
                        style_cell = ParagraphStyle('cell_style', parent=styles['Normal'], fontSize=8, leading=10, alignment=0)
                        style_num = ParagraphStyle('num_style', parent=styles['Normal'], fontSize=8, leading=10, alignment=2)
                        
                        def intestazione_pagina_scadenze(canvas, doc):
                            canvas.saveState(); canvas.setFont('Helvetica', 8); canvas.setFillColor(colors.grey)
                            canvas.drawString(30, 20, f"Report Scadenze dal {formatta_data_italiana(sc_data_ini)} al {formatta_data_italiana(sc_data_fin)} | Stato: {sc_stato} | Tipo: {sc_tipo} | Pagina {doc.page}")
                            canvas.restoreState()

                        elements.append(Paragraph(f"Report Scadenze", styles['Title']))
                        elements.append(Paragraph(f"Filtro Stato: {sc_stato} | Filtro Tipo: {sc_tipo}", styles['Normal']))
                        elements.append(Spacer(1, 12))
                        
                        data_rows = [["Data Scadenza", "Tipo", "Beneficiario", "Categoria", "Importo (€)", "Stato", "Note"]]
                        for _, r in df_scad.iterrows():
                            data_rows.append([formatta_data_italiana(r['data_scadenza']), r['tipo'], Paragraph(str(r['beneficiario']), style_cell), r['categoria_beneficiario'], Paragraph(f"{r['importo']:,.2f}", style_num), r['stato'], Paragraph(str(r['note'] or ""), style_cell)])
                            
                        data_rows.append(["", "", "", "TOTALE GENERALE", f"€ {tot_imp:,.2f}", "", ""])
                        
                        t = Table(data_rows, colWidths=[70, 60, 120, 80, 80, 60, 150], repeatRows=1)
                        t.setStyle(TableStyle([('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#2C3E50")), ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke), ('ALIGN', (0, 0), (-1, -1), 'CENTER'), ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'), ('BACKGROUND', (0, 1), (-1, -2), colors.HexColor("#F4F6F7")), ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7")), ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold')]))
                        elements.append(t)
                        doc.build(elements, onFirstPage=intestazione_pagina_scadenze, onLaterPages=intestazione_pagina_scadenze)
                        st.success(f"PDF generato con successo!")
                        with open(filename, "rb") as f: st.download_button("⬇️ Scarica il PDF Scadenze", data=f, file_name=filename, mime="application/pdf", key="dl_pdf_scadenze")
                    
                    if btn_excel_scad:
                        df_excel_scad = df_scad.copy()
                        df_excel_scad['data_scadenza'] = pd.to_datetime(df_excel_scad['data_scadenza']).dt.strftime('%d/%m/%Y')
                        df_excel_scad = df_excel_scad[['data_scadenza', 'tipo', 'beneficiario', 'categoria_beneficiario', 'importo', 'stato', 'note']].rename(columns={'data_scadenza':'Data Scadenza', 'tipo':'Tipo', 'beneficiario':'Beneficiario', 'categoria_beneficiario':'Categoria', 'importo':'Importo (€)', 'stato':'Stato', 'note':'Note'})
                        
                        scarica_excel(df_excel_scad, f"Report_Scadenze_{datetime.date.today()}.xlsx", "xl_scadenze", "Scadenze")
                        st.success(f"Excel generato con successo!")
            except Exception as e: st.error(f"Errore: {e}")

    # --- TAB 6: REGISTRO GENERALE COSTI ---
    with tab6:
        st.subheader("Registro Generale dei Costi")
        st.write("Elenco di tutti i costi del periodo. Per il saldo per soggetto, consulta la scheda 'Sottoconti'.")
        
        with st.container():
            col_c1, col_c2 = st.columns(2)
            c_data_ini = col_c1.date_input("Periodo Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="c_data_ini")
            c_data_fin = col_c2.date_input("Periodo Al", value=datetime.date.today(), format="DD/MM/YYYY", key="c_data_fin")
            
            col_c3, col_c4, col_c5 = st.columns(3)
            c_cantiere = col_c3.selectbox("Cantiere", opzioni_cantieri, format_func=lambda x: x[0], key="c_cant_sel")
            c_tipologia = col_c4.selectbox("Tipologia", ["Tutti", "Personale", "Materiale", "Amministrativo"], key="c_tipo_sel")
            
            c_fornitore = "Tutti i fornitori"
            c_operaio = "Tutti gli operai"
            c_categoria = "Tutte le categorie"
            
            if c_tipologia in ["Tutti", "Materiale"]:
                try: lista_fornitori = ["Tutti i fornitori"] + get_fornitori()['nome'].tolist()
                except: lista_fornitori = ["Tutti i fornitori"]
                c_fornitore = col_c5.selectbox("Fornitore", lista_fornitori, key="c_forn_sel")
            elif c_tipologia == "Personale":
                try: lista_operai = ["Tutti gli operai"] + get_operai()['nome'].tolist()
                except: lista_operai = ["Tutti gli operai"]
                c_operaio = col_c5.selectbox("Operaio", lista_operai, key="c_op_sel")
            elif c_tipologia == "Amministrativo":
                try:
                    res_cat = supabase.table("categorie_amministrative").select("nome").execute()
                    lista_categorie_amm = ["Tutte le categorie"] + [c['nome'] for c in res_cat.data]
                except:
                    lista_categorie_amm = ["Tutte le categorie"]
                c_categoria = col_c5.selectbox("Categoria", lista_categorie_amm, key="c_cat_sel")
        
        try:
            costi_list = []
            
            if c_tipologia in ["Tutti", "Personale"]:
                q_man = supabase.table("costo_manodopera").select("*").gte("data", str(c_data_ini)).lte("data", str(c_data_fin))
                if c_cantiere[1] != 0: q_man = q_man.eq("cantiere_id", c_cantiere[1])
                if c_operaio != "Tutti gli operai": q_man = q_man.eq("operaio", c_operaio)
                res_man = q_man.execute()
                for r in res_man.data:
                    tot = float(r['totale'])
                    costi_list.append({
                        "Data": r['data'],
                        "Cantiere": cant_map.get(r['cantiere_id'], "Sconosciuto"),
                        "Tipologia": "Personale",
                        "Descrizione": r['operaio'] + " " + (r['descrizione'] or ""),
                        "Imponibile": tot, "IVA": 0.0, "Totale": tot
                    })
            
            if c_tipologia in ["Tutti", "Materiale"]:
                q_mat = supabase.table("costo_materiali").select("*").gte("data", str(c_data_ini)).lte("data", str(c_data_fin))
                if c_cantiere[1] != 0: q_mat = q_mat.eq("cantiere_id", c_cantiere[1])
                if c_fornitore != "Tutti i fornitori": q_mat = q_mat.eq("fornitore", c_fornitore)
                res_mat = q_mat.execute()
                for r in res_mat.data:
                    imp = float(r['imponibile']); aliquota = float(r['iva'])
                    importo_iva = imp * (aliquota / 100)
                    costi_list.append({
                        "Data": r['data'],
                        "Cantiere": cant_map.get(r['cantiere_id'], "Sconosciuto"),
                        "Tipologia": "Materiale",
                        "Descrizione": r['fornitore'],
                        "Imponibile": imp, "IVA": importo_iva, "Totale": imp + importo_iva
                    })
            
            if c_tipologia in ["Tutti", "Amministrativo"]:
                q_amm = supabase.table("costo_amministrativo").select("*").gte("data", str(c_data_ini)).lte("data", str(c_data_fin))
                if c_categoria != "Tutte le categorie": q_amm = q_amm.eq("descrizione", c_categoria)
                res_amm = q_amm.execute()
                for r in res_amm.data:
                    imp = float(r['importo'])
                    costi_list.append({
                        "Data": r['data'],
                        "Cantiere": "Generale",
                        "Tipologia": "Amministrativo",
                        "Descrizione": r['descrizione'],
                        "Imponibile": imp, "IVA": 0.0, "Totale": imp
                    })

            if not costi_list:
                st.warning("Nessun costo trovato con i filtri selezionati.")
            else:
                df_costi = pd.DataFrame(costi_list).sort_values(by="Data", ascending=False)
                
                df_web = df_costi.copy()
                df_web['Data'] = df_web['Data'].apply(formatta_data_italiana)
                df_web = df_web[['Data', 'Cantiere', 'Tipologia', 'Descrizione', 'Imponibile', 'IVA', 'Totale']]
                df_web.columns = ['Data', 'Cantiere', 'Tipologia', 'Descrizione', 'Imp. (€)', 'IVA (€)', 'Tot. Fatt. (€)']
                
                st.markdown(f"**Totale Fatture:** € {df_costi['Totale'].sum():,.2f} (di cui IVA: € {df_costi['IVA'].sum():,.2f})")
                st.dataframe(df_web, use_container_width=True)
                
                st.divider()
                col_btn1, col_btn2 = st.columns(2)
                btn_pdf_costi = col_btn1.button("📄 Genera PDF Registro Costi", type="primary", use_container_width=True)
                btn_excel_costi = col_btn2.button("📊 Genera Excel Registro Costi", type="secondary", use_container_width=True)

                if btn_pdf_costi:
                    try:
                        filename = f"Registro_Costi_{datetime.date.today()}.pdf"
                        doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                        elements = []
                        styles = getSampleStyleSheet()
                        style_cell = ParagraphStyle('cell_style', parent=styles['Normal'], fontSize=7, leading=9, alignment=0)
                        style_num = ParagraphStyle('num_style', parent=styles['Normal'], fontSize=7, leading=9, alignment=2)
                        
                        def intestazione_pagina_costi(canvas, doc):
                            canvas.saveState(); canvas.setFont('Helvetica', 8); canvas.setFillColor(colors.grey)
                            canvas.drawString(30, 20, f"Registro Generale dei Costi dal {formatta_data_italiana(c_data_ini)} al {formatta_data_italiana(c_data_fin)} | Pagina {doc.page}")
                            canvas.restoreState()

                        elements.append(Paragraph("Registro Generale dei Costi", styles['Title']))
                        
                        filter_text = f"Filtro: {c_cantiere[0]} | Tipologia: {c_tipologia}"
                        if c_tipologia in ["Tutti", "Materiale"] and c_fornitore != "Tutti i fornitori":
                            filter_text += f" | Fornitore: {c_fornitore}"
                        if c_tipologia == "Personale" and c_operaio != "Tutti gli operai":
                            filter_text += f" | Operaio: {c_operaio}"
                        if c_tipologia == "Amministrativo" and c_categoria != "Tutte le categorie":
                            filter_text += f" | Categoria: {c_categoria}"
                        elements.append(Paragraph(filter_text, styles['Normal']))
                        elements.append(Spacer(1, 12))
                        
                        data_rows = [["Data", "Cantiere", "Tipologia", "Descrizione", "Imp. Fatt. (€)", "IVA (€)", "Tot. Fatt. (€)"]]
                        for _, r in df_costi.iterrows():
                            data_rows.append([
                                formatta_data_italiana(r['Data']),
                                Paragraph(str(r['Cantiere']), style_cell),
                                str(r['Tipologia']),
                                Paragraph(str(r['Descrizione']), style_cell),
                                Paragraph(f"{r['Imponibile']:,.2f}", style_num),
                                Paragraph(f"{r['IVA']:,.2f}", style_num),
                                Paragraph(f"{r['Totale']:,.2f}", style_num)
                            ])
                        
                        data_rows.append(["", "", "", "TOTALI", f"€ {df_costi['Imponibile'].sum():,.2f}", f"€ {df_costi['IVA'].sum():,.2f}", f"€ {df_costi['Totale'].sum():,.2f}"])
                        
                        t = Table(data_rows, colWidths=[55, 130, 70, 220, 75, 60, 80], repeatRows=1)
                        t.setStyle(TableStyle([
                            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#2C3E50")),
                            ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                            ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                            ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                            ('FONTSIZE', (0, 0), (-1, 0), 8),
                            ('BACKGROUND', (0, 1), (-1, -2), colors.HexColor("#F4F6F7")),
                            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7")),
                            ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
                            ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#ECF0F1"))
                        ]))
                        elements.append(t)
                        doc.build(elements, onFirstPage=intestazione_pagina_costi, onLaterPages=intestazione_pagina_costi)
                        st.success("PDF generato con successo!")
                        with open(filename, "rb") as f:
                            st.download_button("⬇️ Scarica il PDF Registro Costi", data=f, file_name=filename, mime="application/pdf", key="dl_pdf_registro")
                    except Exception as e:
                        st.error(f"Errore PDF: {e}")
                
                if btn_excel_costi:
                    try:
                        df_excel = df_costi.copy()
                        df_excel['Data'] = pd.to_datetime(df_excel['Data']).dt.strftime('%d/%m/%Y')
                        df_excel = df_excel[['Data', 'Cantiere', 'Tipologia', 'Descrizione', 'Imponibile', 'IVA', 'Totale']]
                        df_excel.columns = ['Data', 'Cantiere', 'Tipologia', 'Descrizione', 'Imp. (€)', 'IVA (€)', 'Tot. Fatt. (€)']
                        scarica_excel(df_excel, f"Registro_Costi_{datetime.date.today()}.xlsx", "xl_registro_costi", "Costi")
                        st.success("Excel generato con successo!")
                    except Exception as e:
                        st.error(f"Errore Excel: {e}")
        except Exception as e:
            st.error(f"Errore nel caricamento dei dati: {e}")

    # --- TAB 7: SOTTOCONTI / ESTRATTI CONTO ---
    with tab7:
        st.subheader("📑 Sottoconti (Mastri) / Estratti Conto")
        st.write("Elenco cronologico di tutti i costi e pagamenti per singolo soggetto, con saldo progressivo. L'IVA è inclusa per i Fornitori. Per gli Operai viene mostrato anche il numero di giorni di lavoro (Ore/8). Seleziona **TUTTI** per il riepilogo Dare/Avere/Saldo per soggetto.")
        
        with st.container():
            col_e1, col_e2 = st.columns(2)
            e_data_ini = col_e1.date_input("Periodo Dal", value=datetime.date.today().replace(day=1), format="DD/MM/YYYY", key="sott_data_ini")
            e_data_fin = col_e2.date_input("Periodo Al", value=datetime.date.today(), format="DD/MM/YYYY", key="sott_data_fin")
            
            tipo_entita = st.selectbox("Tipo Soggetto", ["Fornitore", "Operaio", "Categoria Amministrativa"], key="sott_tipo")
            
            if tipo_entita == "Fornitore":
                try: lista = get_fornitori()['nome'].tolist()
                except: lista = []
            elif tipo_entita == "Operaio":
                try: lista = get_operai()['nome'].tolist()
                except: lista = []
            else:
                try: lista = [c['nome'] for c in supabase.table("categorie_amministrative").select("nome").execute().data]
                except: lista = []
            
            if not lista:
                st.warning(f"Nessun {tipo_entita} presente in anagrafica.")
            else:
                lista_con_tutti = ["TUTTI"] + lista
                nome_sel = st.selectbox(f"Seleziona {tipo_entita}", lista_con_tutti, key="sott_nome_sel")
                
                tipo_interno = "Categoria" if tipo_entita == "Categoria Amministrativa" else tipo_entita
                col_label = "Categoria" if tipo_entita == "Categoria Amministrativa" else tipo_entita
                is_operaio = (tipo_interno == "Operaio")
                
                if nome_sel == "TUTTI":
                    # ============================================================
                    # OTTIMIZZAZIONE: 2 query aggregate invece di 2×N
                    # ============================================================
                    with st.spinner("Calcolo riepilogo per tutti i soggetti..."):
                        try:
                            # ---------- QUERY 1: COSTI (Dare) ----------
                            if tipo_interno == "Fornitore":
                                res_costi = supabase.table("costo_materiali").select("fornitore, totale").gte("data", str(e_data_ini)).lte("data", str(e_data_fin)).execute()
                                df_costi_raw = pd.DataFrame(res_costi.data)
                                if not df_costi_raw.empty:
                                    df_costi_agg = df_costi_raw.groupby('fornitore', as_index=False)['totale'].sum()
                                    df_costi_agg.columns = ['soggetto', 'Dare']
                                else:
                                    df_costi_agg = pd.DataFrame(columns=['soggetto', 'Dare'])

                            elif tipo_interno == "Operaio":
                                # Per gli Operai includiamo anche le ore per calcolare i giorni (Ore/8)
                                res_costi = supabase.table("costo_manodopera").select("operaio, totale, ore").gte("data", str(e_data_ini)).lte("data", str(e_data_fin)).execute()
                                df_costi_raw = pd.DataFrame(res_costi.data)
                                if not df_costi_raw.empty:
                                    df_costi_raw['totale'] = pd.to_numeric(df_costi_raw['totale'], errors='coerce').fillna(0.0)
                                    df_costi_raw['ore'] = pd.to_numeric(df_costi_raw['ore'], errors='coerce').fillna(0.0)
                                    df_costi_agg = df_costi_raw.groupby('operaio', as_index=False)[['totale', 'ore']].sum()
                                    df_costi_agg.columns = ['soggetto', 'Dare', 'Ore']
                                else:
                                    df_costi_agg = pd.DataFrame(columns=['soggetto', 'Dare', 'Ore'])

                            else:  # Categoria Amministrativa
                                res_costi = supabase.table("costo_amministrativo").select("descrizione, importo").gte("data", str(e_data_ini)).lte("data", str(e_data_fin)).execute()
                                df_costi_raw = pd.DataFrame(res_costi.data)
                                if not df_costi_raw.empty:
                                    df_costi_agg = df_costi_raw.groupby('descrizione', as_index=False)['importo'].sum()
                                    df_costi_agg.columns = ['soggetto', 'Dare']
                                else:
                                    df_costi_agg = pd.DataFrame(columns=['soggetto', 'Dare'])

                            # ---------- QUERY 2: PAGAMENTI (Avere) ----------
                            tipo_pag_db = {"Fornitore": "Fornitore", "Operaio": "Operaio", "Categoria": "Amministrativo"}.get(tipo_interno, tipo_interno)
                            res_pag = supabase.table("pagamenti").select("riferimento, importo").eq("tipo", tipo_pag_db).gte("data", str(e_data_ini)).lte("data", str(e_data_fin)).execute()
                            df_pag_raw = pd.DataFrame(res_pag.data)
                            if not df_pag_raw.empty:
                                df_pag_agg = df_pag_raw.groupby('riferimento', as_index=False)['importo'].sum()
                                df_pag_agg.columns = ['soggetto', 'Avere']
                            else:
                                df_pag_agg = pd.DataFrame(columns=['soggetto', 'Avere'])

                            # ---------- MERGE ----------
                            df_rie = pd.merge(df_costi_agg, df_pag_agg, on='soggetto', how='outer')
                            df_rie['Dare'] = pd.to_numeric(df_rie['Dare'], errors='coerce').fillna(0.0)
                            df_rie['Avere'] = pd.to_numeric(df_rie['Avere'], errors='coerce').fillna(0.0)
                            
                            # Se Operaio: aggiungo Giorni (Ore/8)
                            if is_operaio:
                                if 'Ore' not in df_rie.columns:
                                    df_rie['Ore'] = 0.0
                                df_rie['Ore'] = pd.to_numeric(df_rie['Ore'], errors='coerce').fillna(0.0)
                                df_rie['Giorni'] = df_rie['Ore'] / 8.0
                            
                            df_rie['Saldo'] = df_rie['Dare'] - df_rie['Avere']

                            df_rie = df_rie[(df_rie['Dare'].abs() >= 0.01) | (df_rie['Avere'].abs() >= 0.01)]
                            df_rie = df_rie[df_rie['soggetto'].isin(lista)]
                            df_rie = df_rie.sort_values('Saldo', ascending=False).reset_index(drop=True)
                            df_rie = df_rie.rename(columns={'soggetto': col_label})

                        except Exception as e:
                            st.error(f"Errore nel calcolo del riepilogo: {e}")
                            if is_operaio:
                                df_rie = pd.DataFrame(columns=[col_label, 'Dare', 'Avere', 'Ore', 'Giorni', 'Saldo'])
                            else:
                                df_rie = pd.DataFrame(columns=[col_label, 'Dare', 'Avere', 'Saldo'])

                    if df_rie.empty:
                        st.info("Nessun movimento nel periodo selezionato per nessun soggetto.")
                    else:
                        tot_dare = df_rie['Dare'].sum()
                        tot_avere = df_rie['Avere'].sum()
                        tot_saldo = df_rie['Saldo'].sum()
                        tot_ore = float(df_rie['Ore'].sum()) if is_operaio else None
                        tot_giorni = float(df_rie['Giorni'].sum()) if is_operaio else None
                        
                        st.markdown(f"### Riepilogo {tipo_entita}")
                        
                        if is_operaio:
                            col_k1, col_k2, col_k3, col_k4 = st.columns(4)
                            col_k1.metric("Totale Dare (Costi)", f"€ {tot_dare:,.2f}")
                            col_k2.metric("Totale Avere (Pagamenti)", f"€ {tot_avere:,.2f}")
                            if tot_saldo > 0.01:
                                col_k3.metric("⚠️ Da Pagare", f"€ {tot_saldo:,.2f}")
                            elif tot_saldo < -0.01:
                                col_k3.metric("A Credito", f"€ {abs(tot_saldo):,.2f}")
                            else:
                                col_k3.metric("Saldo", "In pari")
                            col_k4.metric("Giorni (8h)", f"{tot_giorni:,.1f}", delta=f"{tot_ore:,.1f} ore")
                        else:
                            col_k1, col_k2, col_k3 = st.columns(3)
                            col_k1.metric("Totale Dare (Costi)", f"€ {tot_dare:,.2f}")
                            col_k2.metric("Totale Avere (Pagamenti)", f"€ {tot_avere:,.2f}")
                            if tot_saldo > 0.01:
                                col_k3.metric("⚠️ Da Pagare", f"€ {tot_saldo:,.2f}")
                            elif tot_saldo < -0.01:
                                col_k3.metric("A Credito", f"€ {abs(tot_saldo):,.2f}")
                            else:
                                col_k3.metric("Saldo", "In pari")
                        
                        # Anteprima: colonne diverse se Operaio (aggiunge Ore e Giorni)
                        if is_operaio:
                            df_vis = df_rie[[col_label, 'Ore', 'Giorni', 'Dare', 'Avere', 'Saldo']].copy()
                            df_vis.columns = [col_label, 'Ore', 'Giorni (8h)', 'Dare (€)', 'Avere (€)', 'Saldo (€)']
                            st.dataframe(df_vis.style.format({
                                'Ore': '{:,.1f}',
                                'Giorni (8h)': '{:,.1f}',
                                'Dare (€)': '€ {:,.2f}',
                                'Avere (€)': '€ {:,.2f}',
                                'Saldo (€)': '€ {:,.2f}'
                            }), use_container_width=True)
                        else:
                            df_vis = df_rie.copy()
                            df_vis.columns = [col_label, 'Dare (€)', 'Avere (€)', 'Saldo (€)']
                            st.dataframe(df_vis.style.format({
                                'Dare (€)': '€ {:,.2f}',
                                'Avere (€)': '€ {:,.2f}',
                                'Saldo (€)': '€ {:,.2f}'
                            }), use_container_width=True)
                        
                        st.divider()
                        
                        if st.button("📄 Genera PDF Riepilogo", type="primary", key="sott_pdf_tutti_btn"):
                            try:
                                filename = f"Riepilogo_{tipo_entita.replace(' ', '_')}_{datetime.date.today()}.pdf"
                                doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                                elements = []
                                styles = getSampleStyleSheet()
                                style_cell = ParagraphStyle('cell_t', parent=styles['Normal'], fontSize=8, leading=10, alignment=0)
                                style_num = ParagraphStyle('num_t', parent=styles['Normal'], fontSize=8, leading=10, alignment=2)
                                
                                elements.append(Paragraph(f"Riepilogo {tipo_entita}", styles['Title']))
                                elements.append(Paragraph(f"Periodo: dal {formatta_data_italiana(e_data_ini)} al {formatta_data_italiana(e_data_fin)}", styles['Normal']))
                                elements.append(Spacer(1, 12))
                                
                                if is_operaio:
                                    data_rows = [[col_label, "Ore", "Giorni (8h)", "Dare (€)", "Avere (€)", "Saldo (€)"]]
                                    for _, r in df_rie.iterrows():
                                        data_rows.append([
                                            Paragraph(str(r[col_label]), style_cell),
                                            Paragraph(f"{r['Ore']:,.1f}", style_num),
                                            Paragraph(f"{r['Giorni']:,.1f}", style_num),
                                            Paragraph(f"{r['Dare']:,.2f}", style_num),
                                            Paragraph(f"{r['Avere']:,.2f}", style_num),
                                            Paragraph(f"{r['Saldo']:,.2f}", style_num)
                                        ])
                                    data_rows.append([
                                        "TOTALI",
                                        f"{tot_ore:,.1f}",
                                        f"{tot_giorni:,.1f}",
                                        f"€ {tot_dare:,.2f}",
                                        f"€ {tot_avere:,.2f}",
                                        f"€ {tot_saldo:,.2f}"
                                    ])
                                    col_widths = [170, 60, 65, 95, 95, 95]
                                    idx_saldo = 5
                                else:
                                    data_rows = [[col_label, "Dare (€)", "Avere (€)", "Saldo (€)"]]
                                    for _, r in df_rie.iterrows():
                                        data_rows.append([
                                            Paragraph(str(r[col_label]), style_cell),
                                            Paragraph(f"{r['Dare']:,.2f}", style_num),
                                            Paragraph(f"{r['Avere']:,.2f}", style_num),
                                            Paragraph(f"{r['Saldo']:,.2f}", style_num)
                                        ])
                                    data_rows.append(["TOTALI", f"€ {tot_dare:,.2f}", f"€ {tot_avere:,.2f}", f"€ {tot_saldo:,.2f}"])
                                    col_widths = [250, 100, 100, 100]
                                    idx_saldo = 3
                                
                                t = Table(data_rows, colWidths=col_widths, repeatRows=1)
                                style_cmds = [
                                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#2C3E50")),
                                    ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
                                    ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
                                    ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
                                    ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                                    ('FONTSIZE', (0, 0), (-1, 0), 9),
                                    ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7")),
                                    ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
                                    ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#ECF0F1")),
                                ]
                                for i, (_, r) in enumerate(df_rie.iterrows(), start=1):
                                    if r['Saldo'] > 0.01:
                                        style_cmds.append(('BACKGROUND', (idx_saldo, i), (idx_saldo, i), colors.HexColor("#FADBD8")))
                                    elif r['Saldo'] < -0.01:
                                        style_cmds.append(('BACKGROUND', (idx_saldo, i), (idx_saldo, i), colors.HexColor("#D5F4E6")))
                                
                                t.setStyle(TableStyle(style_cmds))
                                elements.append(t)
                                
                                doc.build(elements)
                                st.success(f"PDF generato: {filename}")
                                with open(filename, "rb") as f:
                                    st.download_button("⬇️ Scarica il PDF", data=f, file_name=filename, mime="application/pdf", key="dl_sott_tutti")
                            except Exception as e:
                                st.error(f"Errore PDF: {e}")
                
                else:
                    df_sc = genera_sottoconto(tipo_interno, nome_sel, e_data_ini, e_data_fin)
                    
                    if df_sc.empty:
                        st.info(f"Nessun movimento per {nome_sel} nel periodo selezionato.")
                    else:
                        tot_dare = df_sc['Dare'].sum()
                        tot_avere = df_sc['Avere'].sum()
                        saldo_fin = df_sc['Saldo'].iloc[-1]
                        
                        # Per Operaio: calcolo ore/giorni nel periodo filtrato
                        ore_operaio = None
                        giorni_operaio = None
                        if is_operaio:
                            try:
                                res_ore = supabase.table("costo_manodopera").select("ore").eq("operaio", nome_sel).gte("data", str(e_data_ini)).lte("data", str(e_data_fin)).execute()
                                if res_ore.data:
                                    ore_operaio = sum(float(x.get('ore') or 0) for x in res_ore.data)
                                    giorni_operaio = ore_operaio / 8.0
                            except Exception:
                                ore_operaio = None
                                giorni_operaio = None
                        
                        st.markdown(f"### Sottoconto: **{nome_sel}**")
                        
                        if is_operaio and giorni_operaio is not None:
                            col_k1, col_k2, col_k3, col_k4 = st.columns(4)
                            col_k1.metric("Totale Costi/Fatture", f"€ {tot_dare:,.2f}")
                            col_k2.metric("Totale Pagamenti", f"€ {tot_avere:,.2f}")
                            if saldo_fin > 0.01:
                                col_k3.metric("⚠️ Da Pagare", f"€ {saldo_fin:,.2f}")
                            elif saldo_fin < -0.01:
                                col_k3.metric("Credito", f"€ {abs(saldo_fin):,.2f}")
                            else:
                                col_k3.metric("Saldo", "In pari")
                            col_k4.metric("Giorni (8h)", f"{giorni_operaio:,.1f}", delta=f"{ore_operaio:,.1f} ore")
                        else:
                            col_k1, col_k2, col_k3 = st.columns(3)
                            col_k1.metric("Totale Costi/Fatture", f"€ {tot_dare:,.2f}")
                            col_k2.metric("Totale Pagamenti", f"€ {tot_avere:,.2f}")
                            if saldo_fin > 0.01:
                                col_k3.metric("⚠️ Da Pagare", f"€ {saldo_fin:,.2f}")
                            elif saldo_fin < -0.01:
                                col_k3.metric("Credito", f"€ {abs(saldo_fin):,.2f}")
                            else:
                                col_k3.metric("Saldo", "In pari")
                        
                        df_vis = df_sc[['Data_it', 'Descrizione', 'Dettaglio', 'Tipo', 'Dare', 'Avere', 'Saldo']].copy()
                        df_vis.columns = ['Data', 'Descrizione', 'Dettaglio', 'Tipo', 'Costi (€)', 'Pagamenti (€)', 'Saldo (€)']
                        
                        st.dataframe(df_vis.style.format({
                            'Costi (€)': '€ {:,.2f}',
                            'Pagamenti (€)': '€ {:,.2f}',
                            'Saldo (€)': '€ {:,.2f}'
                        }), use_container_width=True)
                        
                        st.divider()
                        
                        if st.button("📄 Genera PDF Sottoconto", type="primary", key="sott_pdf_btn"):
                            try:
                                filename = f"Sottoconto_{nome_sel.replace(' ', '_')}_{datetime.date.today()}.pdf"
                                doc = SimpleDocTemplate(filename, pagesize=landscape(A4))
                                elements = []
                                styles = getSampleStyleSheet()
                                style_cell = ParagraphStyle('cell_ec', parent=styles['Normal'], fontSize=7, leading=9, alignment=0)
                                style_num = ParagraphStyle('num_ec', parent=styles['Normal'], fontSize=7, leading=9, alignment=2)
                                
                                elements.append(Paragraph(f"Sottoconto: {nome_sel}", styles['Title']))
                                elements.append(Paragraph(f"Tipo: {tipo_entita} | Periodo: dal {formatta_data_italiana(e_data_ini)} al {formatta_data_italiana(e_data_fin)}", styles['Normal']))
                                
                                # Per Operaio: aggiungo riga con Ore e Giorni (8h)
                                if is_operaio and ore_operaio is not None:
                                    elements.append(Spacer(1, 6))
                                    elements.append(Paragraph(f"<b>Ore lavorate nel periodo:</b> {ore_operaio:,.1f} &nbsp;&nbsp;|&nbsp;&nbsp; <b>Giorni equivalenti (8h):</b> {giorni_operaio:,.1f}", styles['Normal']))
                                
                                elements.append(Spacer(1, 12))
                                
                                data_rows = [["Data", "Descrizione", "Dettaglio", "Tipo", "Costi (€)", "Pagamenti (€)", "Saldo (€)"]]
                                for _, r in df_sc.iterrows():
                                    data_rows.append([
                                        formatta_data_italiana(r['Data']), Paragraph(str(r['Descrizione']), style_cell), Paragraph(str(r['Dettaglio'] or ""), style_cell), r['Tipo'], Paragraph(f"{r['Dare']:,.2f}", style_num), Paragraph(f"{r['Avere']:,.2f}", style_num), Paragraph(f"{r['Saldo']:,.2f}", style_num)
                                    ])
                                
                                data_rows.append(["", "", "", "TOTALI", f"€ {tot_dare:,.2f}", f"€ {tot_avere:,.2f}", f"€ {saldo_fin:,.2f}"])
                                
                                t = Table(data_rows, colWidths=[55, 130, 120, 70, 75, 75, 75], repeatRows=1)
                                style_cmds = [
                                    ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor("#2C3E50")), ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke), ('ALIGN', (0, 0), (-1, -1), 'CENTER'), ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'), ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'), ('FONTSIZE', (0, 0), (-1, 0), 7), ('BACKGROUND', (0, 1), (-1, -2), colors.HexColor("#F4F6F7")), ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor("#BDC3C7")), ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'), ('BACKGROUND', (0, -1), (-1, -1), colors.HexColor("#ECF0F1"))
                                ]
                                
                                for i, (_, r) in enumerate(df_sc.iterrows(), start=1):
                                    if r['Saldo'] > 0.01:
                                        style_cmds.append(('BACKGROUND', (6, i), (6, i), colors.HexColor("#FADBD8")))
                                    elif r['Saldo'] < -0.01:
                                        style_cmds.append(('BACKGROUND', (6, i), (6, i), colors.HexColor("#D5F4E6")))
                                
                                t.setStyle(TableStyle(style_cmds))
                                elements.append(t)
                                elements.append(Spacer(1, 12))
                                
                                if saldo_fin > 0.01: nota = f"<b>Saldo finale: DA PAGARE € {saldo_fin:,.2f}</b>"
                                elif saldo_fin < -0.01: nota = f"<b>Saldo finale: A CREDITO € {abs(saldo_fin):,.2f}</b>"
                                else: nota = "<b>Saldo finale: CONTO IN PARI</b>"
                                elements.append(Paragraph(nota, styles['Normal']))
                                
                                doc.build(elements)
                                st.success(f"PDF generato: {filename}")
                                with open(filename, "rb") as f: st.download_button("⬇️ Scarica il PDF", data=f, file_name=filename, mime="application/pdf")
                            except Exception as e:
                                st.error(f"Errore PDF: {e}")
# --- NAVIGAZIONE ---
if not st.session_state.logged_in:
    login_page()
else:
    with st.sidebar:
        st.markdown(f"### 👤 Utente: {st.session_state.username}")
        if st.session_state.is_viewer: st.info("Modalità Sola Lettura")
        st.divider()
        if st.button("🏠 Home", use_container_width=True, key="sidebar_home"): st.session_state.current_page = "Home"; st.rerun()
        if st.button("👥 Anagrafica", use_container_width=True, key="sidebar_anagrafica"): st.session_state.current_page = "Anagrafica"; st.rerun()
        if st.button("📉 Inserisci Costi", use_container_width=True, key="sidebar_costi"): st.session_state.current_page = "Costi"; st.rerun()
        if st.button("💰 Registra Incassi", use_container_width=True, key="sidebar_incassi"): st.session_state.current_page = "Incassi"; st.rerun()
        if st.button("💸 Registra Pagamenti", use_container_width=True, key="sidebar_riepilogo"): st.session_state.current_page = "Riepilogo"; st.rerun()
        if st.button("📅 Scadenze", use_container_width=True, key="sidebar_scadenze"): st.session_state.current_page = "Scadenze"; st.rerun()
        if st.button("📈 Avanzamento", use_container_width=True, key="sidebar_avanzamento"): st.session_state.current_page = "Avanzamento"; st.rerun()
        if st.button("⚖️ Bilanci di Cantiere", use_container_width=True, key="sidebar_bilanci"): st.session_state.current_page = "Bilanci"; st.rerun()
        if st.button("🖨️ Stampe", use_container_width=True, key="sidebar_stampe"): st.session_state.current_page = "Stampe"; st.rerun()
        if st.session_state.is_admin:
            if st.button("👤 Gestione Utenti", use_container_width=True, key="sidebar_utenti"): st.session_state.current_page = "Utenti"; st.rerun()
        st.divider()
        if st.button("🚪 Logout", type="primary", use_container_width=True, key="sidebar_logout"):
            st.session_state.logged_in = False; st.session_state.is_admin = False; st.session_state.is_viewer = False; st.rerun()

    if st.session_state.current_page == "Home": page_home()
    elif st.session_state.current_page == "Anagrafica": page_anagrafiche()
    elif st.session_state.current_page == "Costi": page_costi()
    elif st.session_state.current_page == "Incassi": page_incassi()
    elif st.session_state.current_page == "Riepilogo": page_riepilogo()
    elif st.session_state.current_page == "Scadenze": page_scadenze()
    elif st.session_state.current_page == "Avanzamento": page_avanzamento()
    elif st.session_state.current_page == "Bilanci": page_bilanci()
    elif st.session_state.current_page == "Stampe": page_stampe()
    elif st.session_state.current_page == "Utenti" and st.session_state.is_admin: page_utenti()
