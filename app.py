from flask import Flask, render_template, redirect, url_for, request, flash
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from flask_mysqldb import MySQL
import MySQLdb.cursors
import bcrypt
from datetime import datetime
from datetime import date


app = Flask(__name__)
app.secret_key = "segredo_super_secreto"

# Configuração MySQL
app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'administrator'
app.config['MYSQL_PASSWORD'] = 'Lisboa123'
app.config['MYSQL_DB'] = 'orcamento'

mysql = MySQL(app)

# Configuração LoginManager
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

# Modelo de utilizador
class User(UserMixin):
    def __init__(self, id, username, id_perfil):
        self.id = id
        self.username = username
        self.id_perfil = id_perfil

@login_manager.user_loader
def load_user(user_id):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute("SELECT * FROM utilizadores WHERE id_user = %s", (user_id,))
    user = cursor.fetchone()
    if user:
        return User(user['id_user'], user['username'], user['id_perfil'])
    return None

@app.route("/")
def home():
    return render_template("home.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form["email"]
        password = request.form["password"].encode('utf-8')
        cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

        # Primeiro procura o utilizador pelo email (sem filtrar validado)
        cursor.execute("SELECT * FROM utilizadores WHERE email=%s", (email,))
        user = cursor.fetchone()

        if user:
            # Verifica password
            if bcrypt.checkpw(password, user["password_hash"].encode("utf-8")):
                # Verifica se está validado
                if user["validado"] == 1:
                    login_user(User(user['id_user'], user['username'], user['id_perfil']))
                    return redirect(url_for("home"))
                else:
                    flash("A sua conta ainda não foi validada pelo administrador.")
            else:
                flash("Password incorreta")
        else:
            flash("Email não encontrado")

    return render_template("login.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        email = request.form['email']
        username = request.form["username"]
        password = request.form["password"].encode('utf-8')
        password_hash = request.form['confirmacaopassword'].encode('utf-8')

        if password != password_hash:
            flash("As passwords não coincidem!")
            return render_template("register.html")

        password_hash = bcrypt.hashpw(password, bcrypt.gensalt())
        query = "INSERT INTO utilizadores (email, username, password_hash, creation_date) values (%s, %s, %s, %s)"
        valores = (email, username, password_hash, datetime.now())

        cursor = mysql.connection.cursor()
        try:
            cursor.execute(query, valores)
            mysql.connection.commit()
            flash("Registo efetuado com sucesso!")
            return redirect(url_for("login"))
        except MySQLdb.IntegrityError:
            flash("Email já existente")
    return render_template("register.html")

@app.route("/perfil/alterar_password", methods=["GET", "POST"])
@login_required
def alterar_password():
    if request.method == "POST":
        password_atual = request.form["password_atual"].encode("utf-8")
        nova_password = request.form["nova_password"].encode("utf-8")
        confirmar_password = request.form["confirmar_password"].encode("utf-8")

        # Verificar se nova password coincide
        if nova_password != confirmar_password:
            flash("A nova password e a confirmação não coincidem.")
            return redirect(url_for("alterar_password"))

        cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
        cursor.execute("SELECT password_hash FROM utilizadores WHERE id_user=%s", (current_user.id,))
        utilizador = cursor.fetchone()

        # Verificar se password atual está correta
        if not bcrypt.checkpw(password_atual, utilizador["password_hash"].encode("utf-8")):
            flash("Password atual incorreta.")
            return redirect(url_for("alterar_password"))

        # Atualizar password
        nova_hash = bcrypt.hashpw(nova_password, bcrypt.gensalt())
        cursor.execute("UPDATE utilizadores SET password_hash=%s WHERE id_user=%s", (nova_hash, current_user.id))
        mysql.connection.commit()
        cursor.close()

        flash("Password alterada com sucesso!")
        return redirect(url_for("perfil"))

    return render_template("alterar_password.html")

@app.route("/dashboard")
@login_required
def dashboard():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    # Obter intervalo de datas do filtro
    data_inicio = request.args.get("data_inicio")
    data_fim = request.args.get("data_fim")

    if data_inicio and data_fim:
        condicao = "t.data_transacao BETWEEN %s AND %s"
        params = (current_user.id, data_inicio, data_fim)
    else:
        condicao = "MONTH(t.data_transacao)=MONTH(CURDATE()) AND YEAR(t.data_transacao)=YEAR(CURDATE())"
        params = (current_user.id,)

    # Totais (dependem do filtro ou mês atual)
    cursor.execute(f"""
        SELECT SUM(valor) AS total FROM transacoes t
        WHERE t.id_utilizador=%s AND t.tipo='receita' AND {condicao}
    """, params)
    receitas_mes = cursor.fetchone()["total"] or 0

    cursor.execute(f"""
        SELECT SUM(valor) AS total FROM transacoes t
        WHERE t.id_utilizador=%s AND t.tipo='despesa' AND {condicao}
    """, params)
    despesas_mes = cursor.fetchone()["total"] or 0

    saldo_atual = receitas_mes - despesas_mes

    # Distribuição por categoria (também depende do filtro ou mês atual)
    cursor.execute(f"""
        SELECT c.nome, SUM(t.valor) AS total
        FROM transacoes t
        JOIN categorias c ON t.id_categoria = c.id_categoria
        WHERE t.id_utilizador=%s AND t.tipo='despesa' AND {condicao}
        GROUP BY c.nome
    """, params)
    resultados = cursor.fetchall()
    categorias = [r["nome"] for r in resultados]
    valores = [float(r["total"]) for r in resultados]

    # Evolução mensal (sempre global, sem filtro)
    cursor.execute("""
        SELECT DATE_FORMAT(t.data_transacao, '%%Y-%%m') AS mes,
               SUM(CASE WHEN t.tipo='receita' THEN t.valor ELSE 0 END) AS receitas,
               SUM(CASE WHEN t.tipo='despesa' THEN t.valor ELSE 0 END) AS despesas,
               SUM(CASE WHEN t.tipo='receita' THEN t.valor ELSE 0 END) -
               SUM(CASE WHEN t.tipo='despesa' THEN t.valor ELSE 0 END) AS saldo
        FROM transacoes t
        WHERE t.id_utilizador=%s
        GROUP BY mes
        ORDER BY mes ASC
    """, (current_user.id,))
    evolucao = cursor.fetchall()

    meses = [r["mes"] for r in evolucao]
    receitas = [float(r["receitas"]) for r in evolucao]
    despesas = [float(r["despesas"]) for r in evolucao]
    saldos = [float(r["saldo"]) for r in evolucao]

 # 🔥 Novo: resumo de projetos
    cursor.execute("""
        SELECT p.id_projeto, p.nome, p.objetivo,
               IFNULL(SUM(m.valor),0) AS saldo
        FROM projetos p
        LEFT JOIN projetos_movimentos m ON p.id_projeto = m.id_projeto
        WHERE p.id_utilizador=%s
        GROUP BY p.id_projeto
    """, (current_user.id,))
    projetos = cursor.fetchall()

    cursor.close()

    return render_template("dashboard.html",
                           receitas_mes=receitas_mes,
                           despesas_mes=despesas_mes,
                           saldo_atual=saldo_atual,
                           categorias=categorias,
                           valores=valores,
                           meses=meses,
                           receitas=receitas,
                           despesas=despesas,
                           saldos=saldos,
                           data_inicio=data_inicio,
                           data_fim=data_fim,
                           projetos=projetos)

@app.route("/categorias")
@login_required
def categorias():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute("""
        SELECT id_categoria, nome, tipo, id_utilizador
        FROM categorias
        WHERE id_utilizador IS NULL OR id_utilizador=%s
        ORDER BY nome ASC
    """, (current_user.id,))
    todas = cursor.fetchall()
    cursor.close()
    return render_template("categorias.html", categorias=todas)

@app.route("/categorias/adicionar", methods=["GET", "POST"])
@login_required
def adicionar_categoria():
    if request.method == "POST":
        nome = request.form["nome"].strip()
        tipo = request.form.get("tipo")

        # Validação simples
        tipos_validos = {"fixa", "semifixa", "variavel"}
        if tipo not in tipos_validos:
            flash("Tipo de categoria inválido. Escolhe fixa, semifixa ou variável.")
            return redirect(url_for("adicionar_categoria"))

        cursor = mysql.connection.cursor()
        cursor.execute("""
            INSERT INTO categorias (nome, tipo, id_utilizador, datacriacao, dataalteracao)
            VALUES (%s, %s, %s, NOW(), NOW())
        """, (nome, tipo, current_user.id))
        mysql.connection.commit()
        cursor.close()

        flash("Categoria adicionada com sucesso!")
        return redirect(url_for("categorias"))

    return render_template("adicionar_categoria.html")

@app.route("/categorias/editar/<int:id_categoria>", methods=["GET", "POST"])
@login_required
def editar_categoria(id_categoria):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    if request.method == "POST":
        nome = request.form["nome"].strip()
        tipo = request.form.get("tipo")

        tipos_validos = {"fixa", "semifixa", "variavel"}
        if tipo not in tipos_validos:
            flash("Tipo de categoria inválido. Escolhe fixa, semifixa ou variável.")
            return redirect(url_for("editar_categoria", id_categoria=id_categoria))

        cursor.execute("""
            UPDATE categorias
            SET nome=%s, tipo=%s, dataalteracao=NOW()
            WHERE id_categoria=%s AND id_utilizador=%s
        """, (nome, tipo, id_categoria, current_user.id))
        mysql.connection.commit()
        cursor.close()

        flash("Categoria atualizada com sucesso!")
        return redirect(url_for("categorias"))

    cursor.execute("""
        SELECT id_categoria, nome, tipo, id_utilizador
        FROM categorias
        WHERE id_categoria=%s AND (id_utilizador=%s OR id_utilizador IS NULL)
    """, (id_categoria, current_user.id))
    categoria = cursor.fetchone()
    cursor.close()

    if not categoria or categoria["id_utilizador"] is None:
        flash("Não podes editar categorias padrão.")
        return redirect(url_for("categorias"))

    return render_template("editar_categoria.html", categoria=categoria)

@app.route("/categorias/eliminar/<int:id_categoria>", methods=["POST"])
@login_required
def eliminar_categoria(id_categoria):
    cursor = mysql.connection.cursor()
    cursor.execute("DELETE FROM categorias WHERE id_categoria=%s AND id_utilizador=%s", (id_categoria, current_user.id))
    mysql.connection.commit()
    cursor.close()
    flash("Categoria eliminada com sucesso!")
    return redirect(url_for("categorias"))

@app.route("/transacoes")
@login_required
def transacoes():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute("""
        SELECT t.id_transacao, t.tipo, t.valor, t.descricao, t.data_transacao, c.nome AS categoria
        FROM transacoes t
        JOIN categorias c ON t.id_categoria = c.id_categoria
        WHERE t.id_utilizador = %s
        ORDER BY t.data_transacao DESC
    """, (current_user.id,))
    todas = cursor.fetchall()
    cursor.close()
    return render_template("transacoes.html", transacoes=todas)

@app.route("/transacoes/adicionar", methods=["GET", "POST"])
@login_required
def adicionar_transacao():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    if request.method == "POST":
        id_categoria = request.form["id_categoria"]
        tipo = request.form["tipo"]
        valor = request.form["valor"]
        descricao = request.form["descricao"]
        data_transacao = request.form["data_transacao"]

        cursor.execute("""
            INSERT INTO transacoes (id_utilizador, id_categoria, tipo, valor, descricao, data_transacao)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (current_user.id, id_categoria, tipo, valor, descricao, data_transacao))
        mysql.connection.commit()
        flash("Transação adicionada com sucesso!")
        return redirect(url_for("transacoes"))

    cursor.execute("SELECT id_categoria, nome FROM categorias WHERE id_utilizador IS NULL OR id_utilizador = %s", (current_user.id,))
    categorias = cursor.fetchall()
    cursor.close()
    return render_template("adicionar_transacao.html", categorias=categorias)

@app.route("/transacoes/editar/<int:id_transacao>", methods=["GET", "POST"])
@login_required
def editar_transacao(id_transacao):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    if request.method == "POST":
        id_categoria = request.form["id_categoria"]
        tipo = request.form["tipo"]
        valor = request.form["valor"]
        descricao = request.form["descricao"]
        data_transacao = request.form["data_transacao"]

        cursor.execute("""
            UPDATE transacoes
            SET id_categoria=%s, tipo=%s, valor=%s, descricao=%s, data_transacao=%s, dataalteracao=NOW()
            WHERE id_transacao=%s AND id_utilizador=%s
        """, (id_categoria, tipo, valor, descricao, data_transacao, id_transacao, current_user.id))
        mysql.connection.commit()
        flash("Transação atualizada com sucesso!")
        return redirect(url_for("transacoes"))

    cursor.execute("SELECT * FROM transacoes WHERE id_transacao=%s AND id_utilizador=%s", (id_transacao, current_user.id))
    transacao = cursor.fetchone()

    cursor.execute("SELECT id_categoria, nome FROM categorias WHERE id_utilizador IS NULL OR id_utilizador = %s", (current_user.id,))
    categorias = cursor.fetchall()
    cursor.close()

    return render_template("editar_transacao.html", transacao=transacao, categorias=categorias)

@app.route("/transacoes/eliminar/<int:id_transacao>", methods=["POST"])
@login_required
def eliminar_transacao(id_transacao):
    cursor = mysql.connection.cursor()
    cursor.execute("DELETE FROM transacoes WHERE id_transacao=%s AND id_utilizador=%s", (id_transacao, current_user.id))
    mysql.connection.commit()
    cursor.close()
    flash("Transação eliminada com sucesso!")
    return redirect(url_for("transacoes"))


@app.route('/perfil')
def perfil():
    return render_template('perfil.html')

@app.route('/validar_utilizadores', methods=['GET', 'POST'])
def validar_utilizadores():
    
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    
    if request.method == 'POST':
        ids_validados = request.form.getlist('validar')
        for uid in ids_validados:
            cursor.execute("UPDATE utilizadores SET validado = TRUE, update_date = NOW() WHERE id_user = %s", (uid,))
        mysql.connection.commit()
        flash("Utilizadores validados com sucesso!")

    cursor.execute("SELECT id_user, username, email, validado FROM utilizadores")
    todos = cursor.fetchall()
    cursor.close()

    return render_template('validar_utilizadores.html', utilizadores=todos)

@app.route("/orcamentos")
@login_required
def orcamentos():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute("""
        SELECT o.id_orcamento, c.nome AS categoria, o.valor, o.ano, o.mes_numero
        FROM orcamentos o
        JOIN categorias c ON o.id_categoria = c.id_categoria
        WHERE o.id_utilizador=%s
        ORDER BY o.ano DESC, o.mes_numero ASC
    """, (current_user.id,))
    todos = cursor.fetchall()
    cursor.close()
    return render_template("orcamentos.html", orcamentos=todos)

@app.route("/orcamentos/adicionar", methods=["GET", "POST"])
@login_required
def adicionar_orcamento():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute("""
        SELECT id_categoria, nome
        FROM categorias
        WHERE id_utilizador=%s OR id_utilizador IS NULL
        ORDER BY nome ASC
    """, (current_user.id,))
    categorias = cursor.fetchall()
    cursor.close()

    if request.method == "POST":
        id_categoria = request.form["id_categoria"]
        ano = request.form["ano"]
        mes_numero = request.form["mes"]
        valor = request.form["valor"]

        cursor = mysql.connection.cursor()
        cursor.execute("""
            INSERT INTO orcamentos (id_utilizador, id_categoria, ano, mes_numero, valor)
            VALUES (%s, %s, %s, %s, %s)
        """, (current_user.id, id_categoria, ano, mes_numero, valor))
        mysql.connection.commit()
        cursor.close()

        flash("Orçamento adicionado com sucesso!")
        return redirect(url_for("orcamentos"))

    return render_template("adicionar_orcamento.html", categorias=categorias)

@app.route("/orcamentos/editar/<int:id_orcamento>", methods=["GET", "POST"])
@login_required
def editar_orcamento(id_orcamento):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    if request.method == "POST":
        id_categoria = request.form["id_categoria"]
        ano = request.form["ano"]
        mes_numero = request.form["mes"]
        valor = request.form["valor"]

        cursor.execute("""
            UPDATE orcamentos
            SET id_categoria=%s, ano=%s, mes_numero=%s, valor=%s, dataalteracao=NOW()
            WHERE id_orcamento=%s AND id_utilizador=%s
        """, (id_categoria, ano, mes_numero, valor, id_orcamento, current_user.id))
        mysql.connection.commit()
        cursor.close()

        flash("Orçamento atualizado com sucesso!")
        return redirect(url_for("orcamentos"))

    # Buscar dados atuais
    cursor.execute("""
        SELECT o.*, c.nome AS categoria_nome
        FROM orcamentos o
        JOIN categorias c ON o.id_categoria = c.id_categoria
        WHERE o.id_orcamento=%s AND o.id_utilizador=%s
    """, (id_orcamento, current_user.id))
    orcamento = cursor.fetchone()

    cursor.execute("""
        SELECT id_categoria, nome
        FROM categorias
        WHERE id_utilizador=%s OR id_utilizador IS NULL
        ORDER BY nome ASC
    """, (current_user.id,))
    categorias = cursor.fetchall()
    cursor.close()

    return render_template("editar_orcamento.html", orcamento=orcamento, categorias=categorias)

@app.route("/orcamentos/eliminar/<int:id_orcamento>", methods=["POST"])
@login_required
def eliminar_orcamento(id_orcamento):
    cursor = mysql.connection.cursor()
    cursor.execute("""
        DELETE FROM orcamentos
        WHERE id_orcamento=%s AND id_utilizador=%s
    """, (id_orcamento, current_user.id))
    mysql.connection.commit()
    cursor.close()

    flash("Orçamento eliminado com sucesso!")
    return redirect(url_for("orcamentos"))

@app.route('/alterar_perfis', methods=['GET', 'POST'])
@login_required
def alterar_perfis():
    if current_user.id_perfil != 1:
        flash("Acesso negado")
        return redirect(url_for("home"))

    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    if request.method == 'POST':
        user_id = request.form['user_id']
        novo_perfil = request.form['id_perfil']
        cursor.execute("UPDATE utilizadores SET id_perfil = %s, update_date = NOW() WHERE id_user = %s", (novo_perfil, user_id))
        mysql.connection.commit()
        flash("Perfil atualizado com sucesso!")

    cursor.execute("""
        SELECT u.id_user, u.username, u.email, u.id_perfil, p.perfil 
        FROM utilizadores u 
        LEFT JOIN perfis p ON u.id_perfil = p.id_perfil
        WHERE u.validado = 1
    """)
    utilizadores = cursor.fetchall()

    cursor.execute("SELECT id_perfil, perfil FROM perfis")
    perfis = cursor.fetchall()
    cursor.close()

    return render_template('alterar_perfis.html', utilizadores=utilizadores, perfis=perfis)

@app.route("/projetos")
@login_required
def projetos():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute("""
        SELECT p.id_projeto, p.nome, p.objetivo,
               IFNULL(SUM(m.valor),0) AS saldo
        FROM projetos p
        LEFT JOIN projetos_movimentos m ON p.id_projeto = m.id_projeto
        WHERE p.id_utilizador=%s
        GROUP BY p.id_projeto
    """, (current_user.id,))
    todos = cursor.fetchall()
    cursor.close()
    return render_template("projetos.html", projetos=todos)

@app.route("/projetos/adicionar", methods=["GET","POST"])
@login_required
def adicionar_projeto():
    if request.method == "POST":
        nome = request.form["nome"]
        descricao = request.form["descricao"]
        objetivo = request.form["objetivo"]

        cursor = mysql.connection.cursor()
        cursor.execute("""
            INSERT INTO projetos (id_utilizador, nome, descricao, objetivo)
            VALUES (%s, %s, %s, %s)
        """, (current_user.id, nome, descricao, objetivo))
        mysql.connection.commit()
        cursor.close()

        flash("Projeto criado com sucesso!")
        return redirect(url_for("projetos"))

    return render_template("adicionar_projeto.html")

@app.route("/projetos/transferir/<int:id_projeto>", methods=["POST"])
@login_required
def transferir_projeto(id_projeto):
    valor = request.form["valor"]

    cursor = mysql.connection.cursor()
    cursor.execute("""
        INSERT INTO projetos_movimentos (id_projeto, valor)
        VALUES (%s, %s)
    """, (id_projeto, valor))
    mysql.connection.commit()
    cursor.close()

    flash("Valor transferido para o projeto!")
    return redirect(url_for("projetos"))

@app.route("/projetos/editar/<int:id_projeto>", methods=["GET", "POST"])
@login_required
def editar_projeto(id_projeto):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    if request.method == "POST":
        nome = request.form["nome"]
        descricao = request.form["descricao"]
        objetivo = request.form["objetivo"]

        cursor.execute("""
            UPDATE projetos
            SET nome=%s, descricao=%s, objetivo=%s
            WHERE id_projeto=%s AND id_utilizador=%s
        """, (nome, descricao, objetivo, id_projeto, current_user.id))
        mysql.connection.commit()
        cursor.close()

        flash("Projeto atualizado com sucesso!")
        return redirect(url_for("projetos"))

    cursor.execute("""
        SELECT * FROM projetos
        WHERE id_projeto=%s AND id_utilizador=%s
    """, (id_projeto, current_user.id))
    projeto = cursor.fetchone()
    cursor.close()

    return render_template("editar_projeto.html", projeto=projeto)

@app.route("/projetos/eliminar/<int:id_projeto>", methods=["POST"])
@login_required
def eliminar_projeto(id_projeto):
    cursor = mysql.connection.cursor()
    cursor.execute("""
        DELETE FROM projetos_movimentos WHERE id_projeto=%s
    """, (id_projeto,))
    cursor.execute("""
        DELETE FROM projetos WHERE id_projeto=%s AND id_utilizador=%s
    """, (id_projeto, current_user.id))
    mysql.connection.commit()
    cursor.close()

    flash("Projeto eliminado com sucesso!")
    return redirect(url_for("projetos"))

@app.route("/projetos/<int:id_projeto>/movimentos")
@login_required
def movimentos_projeto(id_projeto):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)
    cursor.execute("""
    SELECT m.id_movimento, p.nome AS projeto, m.valor, m.data_movimento
    FROM projetos_movimentos m
    JOIN projetos p ON m.id_projeto = p.id_projeto
    WHERE m.id_projeto=%s AND p.id_utilizador=%s
    ORDER BY m.data_movimento DESC
    """, (id_projeto, current_user.id))
    movimentos = cursor.fetchall()
    cursor.close()

    return render_template("movimentos_projeto.html", movimentos=movimentos)

@app.route("/projetos/movimentos/eliminar/<int:id_movimento>", methods=["POST"])
@login_required
def eliminar_movimento(id_movimento):
    cursor = mysql.connection.cursor()
    cursor.execute("""
        DELETE FROM projetos_movimentos
        WHERE id_movimento=%s
    """, (id_movimento,))
    mysql.connection.commit()
    cursor.close()

    flash("Movimento eliminado com sucesso!")
    return redirect(request.referrer or url_for("projetos"))

@app.route("/projetos/movimentos/editar/<int:id_movimento>", methods=["GET", "POST"])
@login_required
def editar_movimento(id_movimento):
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    if request.method == "POST":
        valor = request.form["valor"]
        data_movimento = request.form["data_movimento"]

        cursor.execute("""
            UPDATE projetos_movimentos
            SET valor=%s, data_movimento=%s
            WHERE id_movimento=%s
        """, (valor, data_movimento, id_movimento))
        mysql.connection.commit()
        cursor.close()

        flash("Movimento atualizado com sucesso!")
        return redirect(request.referrer or url_for("projetos"))

    # Buscar dados atuais
    cursor.execute("""
    SELECT m.id_movimento, m.id_projeto, m.valor, m.data_movimento, p.nome AS projeto
    FROM projetos_movimentos m
    JOIN projetos p ON m.id_projeto = p.id_projeto
    WHERE m.id_movimento=%s
    """, (id_movimento,))
    movimento = cursor.fetchone()

    cursor.close()

    return render_template("editar_movimento.html", movimento=movimento)

@app.route("/projetos/dashboard")
@login_required
def projetos_dashboard():
    cursor = mysql.connection.cursor(MySQLdb.cursors.DictCursor)

    # Buscar saldo atual de cada projeto
    cursor.execute("""
        SELECT p.id_projeto, p.nome, p.objetivo,
               IFNULL(SUM(m.valor),0) AS saldo
        FROM projetos p
        LEFT JOIN projetos_movimentos m ON p.id_projeto = m.id_projeto
        WHERE p.id_utilizador=%s
        GROUP BY p.id_projeto
    """, (current_user.id,))
    projetos = cursor.fetchall()

    # Buscar últimos movimentos (ex.: últimos 5)
    cursor.execute("""
        SELECT p.nome AS projeto, m.valor, m.data_movimento
        FROM projetos_movimentos m
        JOIN projetos p ON m.id_projeto = p.id_projeto
        WHERE p.id_utilizador=%s
        ORDER BY m.data_movimento DESC
        LIMIT 5
    """, (current_user.id,))
    ultimos_movimentos = cursor.fetchall()

    cursor.close()

    return render_template("dashboard_projetos.html",
                           projetos=projetos,
                           ultimos_movimentos=ultimos_movimentos)


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("home"))

if __name__ == "__main__":
    app.run(debug=True)