import re
import os, sqlite3, uuid, secrets
from functools import wraps
from datetime import date
from flask import Flask, render_template, request, redirect, url_for, session, flash, g, abort
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

app=Flask(__name__)
app.config.update(SECRET_KEY=os.environ.get('SECRET_KEY','dev-only-change-this-secret'), DATABASE=os.path.join(app.root_path,'krishikart.db'), UPLOAD_FOLDER=os.path.join(app.root_path,'static','uploads'), MAX_CONTENT_LENGTH=5*1024*1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax')
ALLOWED={'png','jpg','jpeg','webp'}; STATUSES=('Pending','Accepted','Packed','Shipped','Delivered','Cancelled')
os.makedirs(app.config['UPLOAD_FOLDER'],exist_ok=True)
def db():
    if 'db' not in g:
        g.db=sqlite3.connect(app.config['DATABASE'],timeout=15); g.db.row_factory=sqlite3.Row; g.db.execute('PRAGMA foreign_keys=ON'); g.db.execute('PRAGMA busy_timeout=15000')
    return g.db
@app.teardown_appcontext
def close_db(_=None):
    c=g.pop('db',None)
    if c: c.close()
def init_db():
    c=db(); c.executescript('''
    CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,email TEXT UNIQUE NOT NULL,phone TEXT,location TEXT,role TEXT NOT NULL CHECK(role IN ('farmer','buyer','admin')),password TEXT NOT NULL,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS products(id INTEGER PRIMARY KEY AUTOINCREMENT,farmer_id INTEGER NOT NULL,name TEXT NOT NULL,category TEXT NOT NULL,description TEXT,price REAL NOT NULL CHECK(price>0),unit TEXT NOT NULL,quantity REAL NOT NULL CHECK(quantity>=0),location TEXT NOT NULL,quality TEXT,image TEXT,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(farmer_id) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY AUTOINCREMENT,product_id INTEGER NOT NULL,buyer_id INTEGER NOT NULL,farmer_id INTEGER NOT NULL,quantity REAL NOT NULL CHECK(quantity>0),total REAL NOT NULL,status TEXT NOT NULL DEFAULT 'Pending',created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(product_id) REFERENCES products(id),FOREIGN KEY(buyer_id) REFERENCES users(id),FOREIGN KEY(farmer_id) REFERENCES users(id));
    ''')
    def cols(t): return {r['name'] for r in c.execute(f'PRAGMA table_info({t})')}
    pc=cols('products')
    for name,typ in [('variety','TEXT'),('harvest_date','TEXT'),('availability','TEXT NOT NULL DEFAULT \'Available\'')]:
        if name not in pc: c.execute(f'ALTER TABLE products ADD COLUMN {name} {typ}')
    oc=cols('orders')
    for name,typ in [('delivery_method',"TEXT NOT NULL DEFAULT 'Pickup'"),('delivery_address','TEXT'),('contact_phone','TEXT'),('estimated_delivery','TEXT'),('updated_at','TIMESTAMP')]:
        if name not in oc: c.execute(f'ALTER TABLE orders ADD COLUMN {name} {typ}')
    c.executescript('''
    CREATE TABLE IF NOT EXISTS order_status_history(id INTEGER PRIMARY KEY AUTOINCREMENT,order_id INTEGER NOT NULL,status TEXT NOT NULL,note TEXT,changed_by INTEGER NOT NULL,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(order_id) REFERENCES orders(id) ON DELETE CASCADE,FOREIGN KEY(changed_by) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS negotiations(id INTEGER PRIMARY KEY AUTOINCREMENT,product_id INTEGER NOT NULL,buyer_id INTEGER NOT NULL,farmer_id INTEGER NOT NULL,quantity REAL NOT NULL, current_price REAL NOT NULL,status TEXT NOT NULL DEFAULT 'Pending',created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(product_id) REFERENCES products(id),FOREIGN KEY(buyer_id) REFERENCES users(id),FOREIGN KEY(farmer_id) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS negotiation_messages(id INTEGER PRIMARY KEY AUTOINCREMENT,negotiation_id INTEGER NOT NULL,sender_id INTEGER NOT NULL,offer_price REAL NOT NULL,message TEXT,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(negotiation_id) REFERENCES negotiations(id) ON DELETE CASCADE,FOREIGN KEY(sender_id) REFERENCES users(id));
    CREATE TABLE IF NOT EXISTS market_prices(id INTEGER PRIMARY KEY AUTOINCREMENT,crop TEXT NOT NULL,location TEXT NOT NULL,market_name TEXT NOT NULL,min_price REAL NOT NULL,max_price REAL NOT NULL,avg_price REAL NOT NULL,unit TEXT NOT NULL DEFAULT 'quintal',price_date TEXT NOT NULL,source_type TEXT NOT NULL DEFAULT 'Admin-entered',notes TEXT,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS deliveries(id INTEGER PRIMARY KEY AUTOINCREMENT,order_id INTEGER UNIQUE NOT NULL,method TEXT NOT NULL,address TEXT,phone TEXT,estimated_date TEXT,status TEXT NOT NULL DEFAULT 'Pending',updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,FOREIGN KEY(order_id) REFERENCES orders(id) ON DELETE CASCADE);
    CREATE TABLE IF NOT EXISTS reviews(id INTEGER PRIMARY KEY AUTOINCREMENT,order_id INTEGER NOT NULL,buyer_id INTEGER NOT NULL,product_id INTEGER NOT NULL,farmer_id INTEGER NOT NULL,product_rating INTEGER NOT NULL CHECK(product_rating BETWEEN 1 AND 5),farmer_rating INTEGER NOT NULL CHECK(farmer_rating BETWEEN 1 AND 5),comment TEXT,moderated INTEGER NOT NULL DEFAULT 0,created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,UNIQUE(order_id),FOREIGN KEY(order_id) REFERENCES orders(id),FOREIGN KEY(buyer_id) REFERENCES users(id),FOREIGN KEY(product_id) REFERENCES products(id),FOREIGN KEY(farmer_id) REFERENCES users(id));
    ''')
    c.execute('CREATE INDEX IF NOT EXISTS idx_negotiations_buyer ON negotiations(buyer_id, id DESC)')
    c.execute('CREATE INDEX IF NOT EXISTS idx_negotiations_farmer ON negotiations(farmer_id, id DESC)')
    c.execute('CREATE INDEX IF NOT EXISTS idx_negotiation_messages_thread ON negotiation_messages(negotiation_id, id)')
    # Backfill history for legacy orders without changing their data.
    for o in c.execute('SELECT id,status,farmer_id FROM orders WHERE id NOT IN (SELECT order_id FROM order_status_history)').fetchall(): c.execute('INSERT INTO order_status_history(order_id,status,note,changed_by) VALUES(?,?,?,?)',(o['id'],o['status'],'Imported existing order status',o['farmer_id']))
    if not c.execute('SELECT id FROM users WHERE email=?',('admin@farmaconnect.local',)).fetchone(): c.execute('INSERT INTO users(name,email,role,password) VALUES(?,?,?,?)',('KrishiKart Admin','admin@farmaconnect.local','admin',generate_password_hash(os.environ.get('ADMIN_PASSWORD','Admin@123'))))
    c.commit()
@app.before_request
def setup():
    # Run schema creation/migrations once per server process, not on every page request.
    if not app.extensions.get('krishikart_schema_ready'):
        init_db()
        app.extensions['krishikart_schema_ready'] = True
    if 'csrf' not in session: session['csrf']=secrets.token_urlsafe(32)
    if request.method=='POST':
        token=request.form.get('_csrf') or request.headers.get('X-CSRF-Token')
        if not token or not secrets.compare_digest(token,session.get('csrf','')): abort(400,'Invalid or missing CSRF token.')
def csrf_field(): return f'<input type="hidden" name="_csrf" value="{session.get("csrf", "")}">'
app.jinja_env.globals['csrf_field']=csrf_field
@app.context_processor
def inject(): return {'current_user':session,'STATUSES':STATUSES}
def login_required(role=None):
    def deco(fn):
        @wraps(fn)
        def wrap(*a,**kw):
            if not session.get('user_id'): flash('Please log in first.','warning'); return redirect(url_for('login'))
            if role and session.get('role')!=role: abort(403)
            return fn(*a,**kw)
        return wrap
    return deco
def safe_float(v,minimum=0):
    try: n=float(v)
    except (ValueError,TypeError): raise ValueError
    if not (n==n and abs(n)!=float('inf')) or n<minimum: raise ValueError
    return n
def save_image(f):
    if not f or not f.filename: return None
    name=secure_filename(f.filename)
    if '.' not in name or name.rsplit('.',1)[1].lower() not in ALLOWED: raise ValueError('Use JPG, PNG or WEBP images only.')
    ext=name.rsplit('.',1)[1].lower(); fn=uuid.uuid4().hex+'.'+ext; f.save(os.path.join(app.config['UPLOAD_FOLDER'],fn)); return fn
@app.route('/about')
def about():
    return render_template('about.html')

@app.route('/')
def index():
    products=db().execute('SELECT p.*,u.name farmer_name FROM products p JOIN users u ON u.id=p.farmer_id WHERE p.quantity>0 ORDER BY p.id DESC LIMIT 6').fetchall(); n=lambda q: db().execute(q).fetchone()[0]
    stats=(n("SELECT COUNT(*) FROM users WHERE role='farmer'"),n("SELECT COUNT(*) FROM users WHERE role='buyer'"),n('SELECT COUNT(*) FROM orders'))
    return render_template('index.html',products=products,stats=stats)
def clean_id(value):
    v=value.strip().lower()
    if '@' in v: return v if re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+',v) else ''
    d=re.sub(r'[\s()+-]','',v)
    if len(d)==12 and d.startswith('91'): d=d[2:]
    return d if re.fullmatch(r'[6-9][0-9]{9}',d) else ''

@app.route('/register',methods=['GET','POST'])
def register():
    if request.method=='POST':
        name=request.form.get('name','').strip(); email=clean_id(request.form.get('identifier','')); pw=request.form.get('password',''); role=request.form.get('role',''); loc=request.form.get('location','').strip()
        if not name or not email or len(pw)<8 or role not in ('farmer','buyer') or not loc: flash('Enter a valid mobile number or email and fill all fields. Password must be at least 8 characters.','danger')
        else:
            try: db().execute('INSERT INTO users(name,email,password,role,phone,location) VALUES(?,?,?,?,?,?)',(name,email,generate_password_hash(pw),role,'' if '@' in email else email,loc)); db().commit(); flash('Account created. Please log in.','success'); return redirect(url_for('login'))
            except sqlite3.IntegrityError: flash('That mobile number or email is already registered.','danger')
    return render_template('auth/register.html')
@app.route('/login',methods=['GET','POST'])
def login():
    if request.method=='POST':
        ident=clean_id(request.form.get('identifier','')); pw=request.form.get('password','')
        rows=db().execute('SELECT * FROM users WHERE email=? OR phone=?',(ident,ident)).fetchall() if ident else []
        u=next((r for r in rows if check_password_hash(r['password'],pw)),None)
        if u: session.clear(); session.update(user_id=u['id'],name=u['name'],role=u['role'],csrf=secrets.token_urlsafe(32)); return redirect(url_for('dashboard'))
        flash('Incorrect mobile number, email or password.','danger')
    return render_template('auth/login.html')
@app.post('/logout')
def logout(): session.clear(); flash('You have logged out.','success'); return redirect(url_for('index'))
def month_series(rows,n=6):
    """Last n months (oldest first) as {'labels','values'}; missing months are zero."""
    today=date.today(); y,m=today.year,today.month; keys=[]
    for _ in range(n):
        keys.append(f'{y:04d}-{m:02d}'); m-=1
        if m==0: y,m=y-1,12
    keys.reverse(); data={r['m']:r['v'] for r in rows}
    return {'labels':[date(int(k[:4]),int(k[5:]),1).strftime('%b') for k in keys],'values':[round(data.get(k) or 0,2) for k in keys]}
def status_breakdown(rows):
    counts={s:0 for s in STATUSES}
    for r in rows:
        if r['status'] in counts: counts[r['status']]+=1
    return counts
@app.route('/dashboard')
@login_required()
def dashboard():
    c=db(); uid=session['user_id']; role=session['role']
    if role=='farmer':
        products=c.execute('SELECT * FROM products WHERE farmer_id=? ORDER BY id DESC',(uid,)).fetchall(); orders=c.execute('SELECT o.*,p.name product_name,p.unit,u.name buyer_name FROM orders o JOIN products p ON p.id=o.product_id JOIN users u ON u.id=o.buyer_id WHERE o.farmer_id=? ORDER BY o.id DESC',(uid,)).fetchall()
        stats={'products':len(products),'stock':sum(p['quantity'] for p in products),'orders':len(orders),'pending':sum(o['status']=='Pending' for o in orders),'completed':sum(o['status']=='Delivered' for o in orders),'earnings':c.execute("SELECT COALESCE(SUM(total),0) n FROM orders WHERE farmer_id=? AND status='Delivered'",(uid,)).fetchone()['n']}
        sales=month_series(c.execute("SELECT strftime('%Y-%m',created_at) m,SUM(total) v FROM orders WHERE farmer_id=? AND status!='Cancelled' GROUP BY m",(uid,)).fetchall())
        open_offers=c.execute("SELECT COUNT(*) n FROM negotiations WHERE farmer_id=? AND status='Pending'",(uid,)).fetchone()['n']
        low_stock=[p for p in products if 0<p['quantity']<=10 and p['availability']!='Archived']
        return render_template('farmer/dashboard.html',products=products,orders=orders,stats=stats,sales=sales,status_counts=status_breakdown(orders),open_offers=open_offers,low_stock=low_stock)
    if role=='buyer':
        orders=c.execute('SELECT o.*,p.name product_name,p.unit,u.name farmer_name FROM orders o JOIN products p ON p.id=o.product_id JOIN users u ON u.id=o.farmer_id WHERE o.buyer_id=? ORDER BY o.id DESC',(uid,)).fetchall()
        spend=month_series(c.execute("SELECT strftime('%Y-%m',created_at) m,SUM(total) v FROM orders WHERE buyer_id=? AND status!='Cancelled' GROUP BY m",(uid,)).fetchall())
        neg_sql='SELECT n.*,p.name product_name,p.unit,f.name farmer_name FROM negotiations n JOIN products p ON p.id=n.product_id JOIN users f ON f.id=n.farmer_id WHERE n.buyer_id=? AND n.status=? ORDER BY n.id DESC'
        counters=c.execute(neg_sql,(uid,'Counter-offered')).fetchall(); accepted=c.execute(neg_sql,(uid,'Accepted')).fetchall()
        to_review=c.execute("SELECT o.id,p.name product_name FROM orders o JOIN products p ON p.id=o.product_id WHERE o.buyer_id=? AND o.status='Delivered' AND o.id NOT IN (SELECT order_id FROM reviews) ORDER BY o.id DESC",(uid,)).fetchall()
        offers_open=c.execute("SELECT COUNT(*) n FROM negotiations WHERE buyer_id=? AND status IN ('Pending','Counter-offered')",(uid,)).fetchone()['n']
        return render_template('buyer/dashboard.html',orders=orders,spend=spend,status_counts=status_breakdown(orders),counters=counters,accepted=accepted,to_review=to_review,reviewable={r['id'] for r in to_review},todo_count=len(counters)+len(accepted)+len(to_review),offers_open=offers_open,in_progress=sum(o['status'] in ('Pending','Accepted','Packed','Shipped') for o in orders),spent=sum(o['total'] for o in orders if o['status']!='Cancelled'))
    stats={k:c.execute(q).fetchone()['n'] for k,q in {'users':'SELECT COUNT(*) n FROM users','products':'SELECT COUNT(*) n FROM products','orders':'SELECT COUNT(*) n FROM orders','reviews':'SELECT COUNT(*) n FROM reviews'}.items()}; users=c.execute('SELECT id,name,email,role,location FROM users ORDER BY id DESC').fetchall(); admin_orders=c.execute('SELECT o.id,o.status,o.total,p.name product_name,b.name buyer_name,f.name farmer_name FROM orders o JOIN products p ON p.id=o.product_id JOIN users b ON b.id=o.buyer_id JOIN users f ON f.id=o.farmer_id ORDER BY o.id DESC LIMIT 100').fetchall(); reviews=c.execute('SELECT r.*,p.name product_name,u.name buyer_name FROM reviews r JOIN products p ON p.id=r.product_id JOIN users u ON u.id=r.buyer_id ORDER BY r.id DESC').fetchall(); admin_products=c.execute('SELECT p.*,u.name farmer_name FROM products p JOIN users u ON u.id=p.farmer_id ORDER BY p.id DESC').fetchall()
    gmv=month_series(c.execute("SELECT strftime('%Y-%m',created_at) m,SUM(total) v FROM orders WHERE status!='Cancelled' GROUP BY m").fetchall())
    status_counts=status_breakdown(c.execute('SELECT status FROM orders').fetchall())
    role_counts={'Farmers':sum(u['role']=='farmer' for u in users),'Buyers':sum(u['role']=='buyer' for u in users),'Admins':sum(u['role']=='admin' for u in users)}
    volume=c.execute("SELECT COALESCE(SUM(total),0) n FROM orders WHERE status!='Cancelled'").fetchone()['n']
    return render_template('admin/dashboard.html',stats=stats,users=users,admin_orders=admin_orders,reviews=reviews,admin_products=admin_products,prices=c.execute('SELECT * FROM market_prices ORDER BY price_date DESC').fetchall(),gmv=gmv,status_counts=status_counts,role_counts=role_counts,volume=volume)
@app.route('/marketplace')
def marketplace():
    q=request.args.get('q','').strip(); category=request.args.get('category','').strip(); location=request.args.get('location','').strip(); quality=request.args.get('quality','').strip(); max_price=request.args.get('max_price','').strip()
    sql='''SELECT p.*,u.name farmer_name,COALESCE((SELECT AVG(product_rating) FROM reviews r WHERE r.product_id=p.id AND r.moderated=0),0) rating FROM products p JOIN users u ON u.id=p.farmer_id WHERE p.quantity>0'''; args=[]
    if q: sql+=' AND (p.name LIKE ? OR p.description LIKE ? OR p.variety LIKE ?)'; args += [f'%{q}%']*3
    if category: sql+=' AND p.category=?'; args.append(category)
    if location: sql+=' AND p.location LIKE ?'; args.append('%'+location+'%')
    if quality: sql+=' AND p.quality LIKE ?'; args.append('%'+quality+'%')
    if max_price:
        try: sql+=' AND p.price<=?'; args.append(safe_float(max_price))
        except ValueError: flash('Invalid maximum price filter.','warning')
    products=db().execute(sql+' ORDER BY p.created_at DESC',args).fetchall(); return render_template('marketplace.html',products=products,q=q,category=category,location=location,quality=quality,max_price=max_price)
@app.route('/product/<int:pid>')
def product_detail(pid):
    p=db().execute('''SELECT p.*,u.name farmer_name,u.phone farmer_phone,COALESCE((SELECT AVG(product_rating) FROM reviews r WHERE r.product_id=p.id AND moderated=0),0) rating,COALESCE((SELECT AVG(farmer_rating) FROM reviews r WHERE r.farmer_id=p.farmer_id AND moderated=0),0) farmer_rating FROM products p JOIN users u ON u.id=p.farmer_id WHERE p.id=?''',(pid,)).fetchone()
    if not p: abort(404)
    reviews=db().execute('SELECT r.*,u.name buyer_name FROM reviews r JOIN users u ON u.id=r.buyer_id WHERE r.product_id=? AND r.moderated=0 ORDER BY r.id DESC',(pid,)).fetchall(); return render_template('product_detail.html',product=p,reviews=reviews)
def product_form(product=None):
    try:
        name=request.form.get('name','').strip(); category=request.form.get('category','').strip(); loc=request.form.get('location','').strip(); price=safe_float(request.form.get('price'),0.00001); qty=safe_float(request.form.get('quantity'),0)
        if not name or not category or not loc: raise ValueError
        image=save_image(request.files.get('image'))
        values=(name,category,request.form.get('description','').strip(),price,request.form.get('unit','kg'),qty,loc,request.form.get('quality','').strip(),image,request.form.get('variety','').strip(),request.form.get('harvest_date') or None)
        return values
    except ValueError as e: raise ValueError(str(e) or 'Check required product fields, price and quantity.')
@app.route('/farmer/product/new',methods=['GET','POST'])
@login_required('farmer')
def add_product():
    if request.method=='POST':
        try:
            v=product_form(); db().execute('INSERT INTO products(farmer_id,name,category,description,price,unit,quantity,location,quality,image,variety,harvest_date) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(session['user_id'],*v)); db().commit(); flash('Crop listing published.','success'); return redirect(url_for('dashboard'))
        except ValueError as e: flash(str(e) or 'Invalid product details.','danger')
    return render_template('farmer/product_form.html',product=None)
@app.route('/farmer/product/<int:pid>/edit',methods=['GET','POST'])
@login_required('farmer')
def edit_product(pid):
    p=db().execute('SELECT * FROM products WHERE id=? AND farmer_id=?',(pid,session['user_id'])).fetchone()
    if not p: abort(404)
    if request.method=='POST':
        try:
            v=product_form(p); image=v[8] or p['image']; v=v[:8]+(image,)+v[9:]; db().execute('UPDATE products SET name=?,category=?,description=?,price=?,unit=?,quantity=?,location=?,quality=?,image=?,variety=?,harvest_date=? WHERE id=? AND farmer_id=?',(*v,pid,session['user_id'])); db().commit(); flash('Listing updated.','success'); return redirect(url_for('dashboard'))
        except ValueError as e: flash(str(e) or 'Invalid product details.','danger')
    return render_template('farmer/product_form.html',product=p)
@app.post('/farmer/product/<int:pid>/delete')
@login_required('farmer')
def delete_product(pid):
    c=db(); used=c.execute('SELECT COUNT(*) n FROM orders WHERE product_id=?',(pid,)).fetchone()['n']
    if used: c.execute('UPDATE products SET quantity=0,availability="Archived" WHERE id=? AND farmer_id=?',(pid,session['user_id'])); flash('Product has order history and was archived instead of deleted.','warning')
    else: c.execute('DELETE FROM products WHERE id=? AND farmer_id=?',(pid,session['user_id'])); flash('Product deleted.','success')
    c.commit(); return redirect(url_for('dashboard'))
@app.post('/order/<int:pid>')
@login_required('buyer')
def place_order(pid):
    c=db();
    try: qty=safe_float(request.form.get('quantity'),0.00001)
    except ValueError: flash('Enter a valid quantity.','danger'); return redirect(url_for('product_detail',pid=pid))
    method=request.form.get('delivery_method','Pickup'); address=request.form.get('delivery_address','').strip(); phone=request.form.get('contact_phone','').strip()
    if method not in ('Pickup','Delivery') or (method=='Delivery' and (not address or not phone)): flash('Provide delivery address and contact number for delivery.','danger'); return redirect(url_for('product_detail',pid=pid))
    try:
        c.execute('BEGIN IMMEDIATE'); p=c.execute('SELECT * FROM products WHERE id=?',(pid,)).fetchone()
        if not p or p['farmer_id']==session['user_id'] or p['quantity']<qty: raise ValueError('Product unavailable or stock is insufficient.')
        c.execute('UPDATE products SET quantity=quantity-? WHERE id=? AND quantity>=?',(qty,pid,qty));
        if c.execute('SELECT changes()').fetchone()[0]!=1: raise ValueError('Stock changed. Please try again.')
        cur=c.execute('INSERT INTO orders(product_id,buyer_id,farmer_id,quantity,total,delivery_method,delivery_address,contact_phone) VALUES(?,?,?,?,?,?,?,?)',(pid,session['user_id'],p['farmer_id'],qty,qty*p['price'],method,address or None,phone or None)); oid=cur.lastrowid
        c.execute('INSERT INTO order_status_history(order_id,status,note,changed_by) VALUES(?,?,?,?)',(oid,'Pending','Order placed',session['user_id'])); c.execute('INSERT INTO deliveries(order_id,method,address,phone) VALUES(?,?,?,?)',(oid,method,address or None,phone or None)); c.commit(); flash('Order placed successfully.','success'); return redirect(url_for('track_order',oid=oid))
    except (ValueError,sqlite3.Error) as e: c.rollback(); flash(str(e) if isinstance(e,ValueError) else 'Could not place order. Please retry.','danger'); return redirect(url_for('product_detail',pid=pid))
@app.route('/order/<int:oid>')
@login_required()
def track_order(oid):
    o=db().execute('SELECT o.*,p.name product_name,p.unit,u.name farmer_name,b.name buyer_name FROM orders o JOIN products p ON p.id=o.product_id JOIN users u ON u.id=o.farmer_id JOIN users b ON b.id=o.buyer_id WHERE o.id=?',(oid,)).fetchone()
    if not o or session['user_id'] not in (o['buyer_id'],o['farmer_id']) and session['role']!='admin': abort(404)
    history=db().execute('SELECT h.*,u.name actor FROM order_status_history h JOIN users u ON u.id=h.changed_by WHERE order_id=? ORDER BY id',(oid,)).fetchall(); return render_template('order_tracking.html',order=o,history=history)
@app.post('/farmer/order/<int:oid>/status')
@login_required('farmer')
def update_order(oid):
    c=db(); new=request.form.get('status'); note=request.form.get('note','').strip();
    if new not in STATUSES: abort(400)
    try:
        c.execute('BEGIN IMMEDIATE'); o=c.execute('SELECT * FROM orders WHERE id=? AND farmer_id=?',(oid,session['user_id'])).fetchone()
        allowed={'Pending':['Accepted','Cancelled'],'Accepted':['Packed','Cancelled'],'Packed':['Shipped','Cancelled'],'Shipped':['Delivered'],'Delivered':[],'Cancelled':[]}
        if not o or new not in allowed.get(o['status'],[]): raise ValueError('Invalid order status transition.')
        c.execute('UPDATE orders SET status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(new,oid)); c.execute('INSERT INTO order_status_history(order_id,status,note,changed_by) VALUES(?,?,?,?)',(oid,new,note or None,session['user_id']))
        c.execute('UPDATE deliveries SET status=?,updated_at=CURRENT_TIMESTAMP WHERE order_id=?',(new,oid))
        if new=='Cancelled': c.execute('UPDATE products SET quantity=quantity+? WHERE id=?',(o['quantity'],o['product_id']))
        c.commit(); flash('Order status updated.','success')
    except (ValueError,sqlite3.Error) as e: c.rollback(); flash(str(e) if isinstance(e,ValueError) else 'Unable to update order.','danger')
    return redirect(url_for('dashboard'))
@app.route('/negotiations')
@login_required()
def negotiations():
    uid=session['user_id']; col='buyer_id' if session['role']=='buyer' else 'farmer_id'
    c=db()
    rows=c.execute(f'''SELECT n.*,p.name product_name,p.unit,u.name buyer_name,f.name farmer_name
        FROM negotiations n JOIN products p ON p.id=n.product_id
        JOIN users u ON u.id=n.buyer_id JOIN users f ON f.id=n.farmer_id
        WHERE n.{col}=? ORDER BY n.id DESC LIMIT 100''',(uid,)).fetchall()
    messages={}
    if rows:
        ids=[row['id'] for row in rows]
        placeholders=','.join('?' for _ in ids)
        all_messages=c.execute(f'''SELECT m.*,u.name sender_name FROM negotiation_messages m
            JOIN users u ON u.id=m.sender_id WHERE m.negotiation_id IN ({placeholders})
            ORDER BY m.negotiation_id,m.id''',ids).fetchall()
        for message in all_messages:
            messages.setdefault(message['negotiation_id'],[]).append(message)
    return render_template('negotiations.html',negotiations=rows,messages=messages)

@app.post('/product/<int:pid>/offer')
@login_required('buyer')
def make_offer(pid):
    c=db()
    try:
        price=safe_float(request.form.get('offer_price'),0.00001)
        qty=safe_float(request.form.get('quantity'),0.00001)
        c.execute('BEGIN IMMEDIATE')
        p=c.execute('SELECT * FROM products WHERE id=? AND quantity>=?',(pid,qty)).fetchone()
        if not p or p['farmer_id']==session['user_id']:
            raise ValueError('Product unavailable or insufficient stock.')
        cur=c.execute('INSERT INTO negotiations(product_id,buyer_id,farmer_id,quantity,current_price) VALUES(?,?,?,?,?)',
                      (pid,session['user_id'],p['farmer_id'],qty,price))
        c.execute('INSERT INTO negotiation_messages(negotiation_id,sender_id,offer_price,message) VALUES(?,?,?,?)',
                  (cur.lastrowid,session['user_id'],price,request.form.get('message','').strip()))
        c.commit()
        flash('Your price offer was sent to the farmer. You can follow replies from Negotiations.', 'success')
    except ValueError as e:
        c.rollback()
        flash(str(e), 'danger')
    except sqlite3.Error:
        c.rollback()
        app.logger.exception('Unable to save buyer price offer for product %s', pid)
        flash('The offer could not be saved right now. Please try again.', 'danger')
    # Return to the product page instead of loading the full negotiation history immediately.
    return redirect(url_for('product_detail',pid=pid))
@app.post('/product/<int:pid>/trade')
@login_required('buyer')
def trade(pid):
    """Single purchase form: listed price -> direct order, different price -> negotiation offer."""
    p=db().execute('SELECT price FROM products WHERE id=?',(pid,)).fetchone()
    if not p: abort(404)
    raw=request.form.get('offer_price','').strip()
    try: offer=safe_float(raw,0.00001) if raw else None
    except ValueError: flash('Enter a valid price.','danger'); return redirect(url_for('product_detail',pid=pid))
    if offer is None or abs(offer-p['price'])<0.005: return place_order.__wrapped__(pid)
    return make_offer.__wrapped__(pid)
@app.post('/negotiation/<int:nid>/respond')
@login_required()
def respond_offer(nid):
    c=db(); n=c.execute('SELECT * FROM negotiations WHERE id=?',(nid,)).fetchone()
    if not n or session['user_id'] not in (n['buyer_id'],n['farmer_id']): abort(404)
    action=request.form.get('action'); price=request.form.get('price','')
    if n['status'] not in ('Pending','Counter-offered'): flash('Negotiation is already closed.','warning'); return redirect(url_for('negotiations'))
    farmer=session['role']=='farmer'
    if action=='counter':
        if not farmer: abort(403)
        try: p=safe_float(price,0.00001)
        except ValueError: flash('Enter a valid counter price.','danger'); return redirect(url_for('negotiations'))
        status='Counter-offered'
    elif action in ('accept','reject'):
        if action=='accept' and n['status']=='Counter-offered' and farmer: abort(403)
        if action=='accept' and n['status']=='Pending' and not farmer: abort(403)
        p=n['current_price']; status='Accepted' if action=='accept' else 'Rejected'
    else: abort(400)
    c.execute('UPDATE negotiations SET current_price=?,status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',(p,status,nid)); c.execute('INSERT INTO negotiation_messages(negotiation_id,sender_id,offer_price,message) VALUES(?,?,?,?)',(nid,session['user_id'],p,request.form.get('message','').strip() or action)); c.commit(); flash('Negotiation updated.','success'); return redirect(url_for('negotiations'))
@app.post('/negotiation/<int:nid>/order')
@login_required('buyer')
def order_from_offer(nid):
    c=db(); n=c.execute('SELECT * FROM negotiations WHERE id=? AND buyer_id=? AND status="Accepted"',(nid,session['user_id'])).fetchone()
    if not n: abort(404)
    try:
        c.execute('BEGIN IMMEDIATE'); p=c.execute('SELECT * FROM products WHERE id=? AND quantity>=?',(n['product_id'],n['quantity'])).fetchone()
        if not p: raise ValueError('Insufficient stock.')
        c.execute('UPDATE products SET quantity=quantity-? WHERE id=? AND quantity>=?',(n['quantity'],n['product_id'],n['quantity']))
        method=request.form.get('delivery_method','Pickup'); address=request.form.get('delivery_address','').strip(); phone=request.form.get('contact_phone','').strip()
        if method not in ('Pickup','Delivery') or (method=='Delivery' and (not address or not phone)): raise ValueError('Delivery details are required.')
        cur=c.execute('INSERT INTO orders(product_id,buyer_id,farmer_id,quantity,total,delivery_method,delivery_address,contact_phone) VALUES(?,?,?,?,?,?,?,?)',(p['id'],session['user_id'],n['farmer_id'],n['quantity'],n['quantity']*n['current_price'],method,address or None,phone or None)); oid=cur.lastrowid
        c.execute('INSERT INTO order_status_history(order_id,status,note,changed_by) VALUES(?,?,?,?)',(oid,'Pending','Created from accepted negotiation',session['user_id'])); c.execute('INSERT INTO deliveries(order_id,method,address,phone) VALUES(?,?,?,?)',(oid,method,address or None,phone or None)); c.commit(); flash('Order created at negotiated price.','success'); return redirect(url_for('track_order',oid=oid))
    except (ValueError,sqlite3.Error) as e: c.rollback(); flash(str(e) if isinstance(e,ValueError) else 'Order could not be created.','danger'); return redirect(url_for('negotiations'))
@app.route('/market-prices')
def market_prices():
    crop=request.args.get('crop','').strip(); loc=request.args.get('location','').strip(); sql='SELECT * FROM market_prices WHERE 1=1'; args=[]
    if crop: sql+=' AND crop LIKE ?'; args.append('%'+crop+'%')
    if loc: sql+=' AND location LIKE ?'; args.append('%'+loc+'%')
    prices=db().execute(sql+' ORDER BY price_date DESC',args).fetchall(); return render_template('market_prices.html',prices=prices,crop=crop,location=loc)
@app.post('/admin/market-price')
@login_required('admin')
def add_market_price():
    try:
        crop=request.form['crop'].strip(); loc=request.form['location'].strip(); market=request.form['market_name'].strip(); mn=safe_float(request.form['min_price']); mx=safe_float(request.form['max_price']); avg=safe_float(request.form['avg_price']); dt=request.form['price_date']; unit=request.form.get('unit','quintal')
        if not crop or not loc or not market or not (mn<=avg<=mx) or not dt: raise ValueError
        db().execute('INSERT INTO market_prices(crop,location,market_name,min_price,max_price,avg_price,unit,price_date,source_type,notes) VALUES(?,?,?,?,?,?,?,?,?,?)',(crop,loc,market,mn,mx,avg,unit,dt,'Admin-entered',request.form.get('notes','').strip())); db().commit(); flash('Market reference price saved as admin-entered data.','success')
    except (ValueError,KeyError): flash('Enter valid market price details (minimum ≤ average ≤ maximum).','danger')
    return redirect(url_for('market_prices'))
@app.post('/order/<int:oid>/review')
@login_required('buyer')
def add_review(oid):
    c=db(); o=c.execute('SELECT * FROM orders WHERE id=? AND buyer_id=? AND status="Delivered"',(oid,session['user_id'])).fetchone()
    if not o: abort(403)
    try: pr=int(request.form.get('product_rating')); fr=int(request.form.get('farmer_rating')); assert 1<=pr<=5 and 1<=fr<=5
    except (ValueError,AssertionError): flash('Ratings must be between 1 and 5.','danger'); return redirect(url_for('track_order',oid=oid))
    try: c.execute('INSERT INTO reviews(order_id,buyer_id,product_id,farmer_id,product_rating,farmer_rating,comment) VALUES(?,?,?,?,?,?,?)',(oid,session['user_id'],o['product_id'],o['farmer_id'],pr,fr,request.form.get('comment','').strip())); c.commit(); flash('Thank you for reviewing your purchase.','success')
    except sqlite3.IntegrityError: flash('A review already exists for this order.','warning')
    return redirect(url_for('track_order',oid=oid))
@app.post('/admin/review/<int:rid>/moderate')
@login_required('admin')
def moderate_review(rid):
    db().execute('UPDATE reviews SET moderated=1 WHERE id=?',(rid,)); db().commit(); flash('Review hidden from public display.','success'); return redirect(url_for('dashboard'))

@app.post('/admin/user/<int:uid>/role')
@login_required('admin')
def admin_user_role(uid):
    role=request.form.get('role')
    if role not in ('farmer','buyer','admin') or uid==session['user_id']:
        flash('Invalid role change. You cannot change your own role.','danger'); return redirect(url_for('dashboard'))
    cur=db().execute('UPDATE users SET role=? WHERE id=?',(role,uid)); db().commit()
    flash('User role updated.' if cur.rowcount else 'User not found.','success' if cur.rowcount else 'warning'); return redirect(url_for('dashboard'))
@app.post('/admin/product/<int:pid>/archive')
@login_required('admin')
def admin_archive_product(pid):
    cur=db().execute("UPDATE products SET quantity=0,availability='Archived' WHERE id=?",(pid,)); db().commit(); flash('Product archived.' if cur.rowcount else 'Product not found.','success' if cur.rowcount else 'warning'); return redirect(url_for('dashboard'))
@app.errorhandler(403)
def forbidden(_): return render_template('errors/404.html'),403
@app.errorhandler(404)
def missing(_): return render_template('errors/404.html'),404
@app.errorhandler(400)
def bad_request(e): return str(e.description or 'Bad request'),400
@app.errorhandler(413)
def too_large(_): return 'Image is too large. Maximum upload size is 5 MB.',413
if __name__=='__main__': app.run(debug=os.environ.get('FLASK_DEBUG')=='1')
