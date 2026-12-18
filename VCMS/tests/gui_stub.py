"""Exercise real GUI constructor and callback wiring without opening a desktop window."""
from unittest.mock import patch
from pathlib import Path
import sys, tempfile
from datetime import datetime
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import VCMS_Full_System_v1_2 as v
class Widget:
    def __init__(self,*args,**kwargs):
        self.value=kwargs.get('value','')
        self.opts=kwargs; self.rows={}; self.sel=(); self.pages=[]
    def __getattr__(self,name):
        if name in ('title','geometry','configure','minsize','protocol','pack','grid','place','bind','heading','column','tag_configure','theme_use','map','see','destroy','yview'): return lambda *a,**kw: None
        raise AttributeError(name)
    def config(self,**kw): self.opts.update(kw)
    def get(self,*a): return self.value
    def set(self,val): self.value=val
    def insert(self,*a,**kw):
        if 'iid' in kw: self.rows[kw['iid']]=kw.get('values',()); return kw['iid']
        self.value=str(a[-1])
    def delete(self,*a):
        if a and a[0] in self.rows:
            for iid in a: self.rows.pop(iid,None)
        else: self.value=''
    def get_children(self): return tuple(self.rows)
    def selection(self): return self.sel
    def selection_set(self,i): self.sel=(i,)
    def exists(self,i): return i in self.rows
    def add(self,page,**kw): self.pages.append(page)
    def tabs(self): return self.pages

for name in ('Frame','Label','Button','Text','LabelFrame','Checkbutton','StringVar','BooleanVar'):
    setattr(v.tk,name,Widget)
for name in ('Style','Frame','Label','Button','Entry','Labelframe','LabelFrame','Radiobutton','Separator','Combobox','Treeview','Notebook','Scrollbar'):
    setattr(v.ttk,name,Widget)

with tempfile.TemporaryDirectory() as folder:
    s=v.ClinicStore(folder)
    a=v.VCMSGUI(Widget(),s)
    assert len(a.notebook.tabs())==5
    today=datetime.now().date().isoformat()
    with patch.object(v.messagebox,'showinfo'),patch.object(v.messagebox,'showerror') as errors,patch.object(v.messagebox,'askyesno',return_value=True),patch.object(v.simpledialog,'askstring',return_value='Treatment completed'):
        for e,val in ((a.ent_owner_id,'O1'),(a.ent_owner_name,'Test Owner'),(a.ent_contact,'0123456789'),
                      (a.ent_pet_id,'P1'),(a.ent_pet_name,'Test Pet'),(a.ent_pet_age,'4')): a.fill(e,val)
        a.var_membership.set('Member'); a.handle_registration()
        for e,val in ((a.ent_med_id,'M1'),(a.ent_med_name,'Example'),(a.ent_med_price,'4.00'),(a.ent_med_stock,'15'),(a.ent_med_min,'10')): a.fill(e,val)
        a.handle_save_medicine()
        a.fill(a.ent_app_pet,'P1'); a.fill(a.ent_app_date,today); a.var_emergency.set(False)
        a.handle_booking(); a.handle_set_status('Checked-In'); a.handle_set_status('In Treatment')
        a.fill(a.ent_disp_qty,'10'); a.handle_add_medicine()
        a.handle_set_status('Completed')
        assert a.lbl_val_net.opts['text']=='85.00',a.lbl_val_net.opts
        a.fill(a.ent_pay_amt,'50'); a.handle_payment(); a.fill(a.ent_pay_amt,'35'); a.handle_payment()
        a.handle_generate_report(); a.handle_export_receipt()
        assert not errors.called, errors.call_args_list
        assert a.report_labels['payments'].opts['text']=='85.00'
        assert a.lbl_balance.opts['text']=='0.00'
        assert len(list(Path(folder,'receipts').glob('*.txt')))==2
        assert len(list(Path(folder,'reports').glob('*.txt')))==1
        assert 'Payment Received' in a.txt_receipt.value
        a.handle_clear_form(); a.fill(a.ent_pet_id,'P1'); a.handle_search_pet()
        assert a.ent_owner_id.get()=='O1' and a.ent_pet_name.get()=='Test Pet'
        a.fill(a.ent_owner_name,'Updated Owner'); a.handle_update_owner()
        assert s.data['owners']['O1']['name']=='Updated Owner'
        a.handle_search_owner()
        a.fill(a.ent_pet_name,'Updated Pet'); a.handle_registration(True)
        assert s.data['pets']['P1']['name']=='Updated Pet'
        # Two pets competing for the same vet: the second receives the offered alternative.
        a.fill(a.ent_pet_id,'P2'); a.fill(a.ent_pet_name,'Second Pet'); a.handle_registration()
        a.fill(a.ent_pet_id,'P3'); a.fill(a.ent_pet_name,'Third Pet'); a.handle_registration()
        a.fill(a.ent_app_pet,'P2'); a.cb_slot.set(v.SLOTS[1]); a.cb_vet.set(v.VETS[0]); a.handle_booking()
        a.fill(a.ent_app_pet,'P3'); a.cb_vet.set(v.VETS[0]); a.handle_booking()
        sel=a.selected_app(); assert s.data['appointments'][sel]['vet']==v.VETS[1]
        a.handle_load_appointment(); a.cb_slot.set(v.SLOTS[2]); a.handle_reschedule()
        assert s.data['appointments'][sel]['slot']==v.SLOTS[2]
        a.handle_cancel_booking(); assert s.data['appointments'][sel]['status']=='Cancelled'
        for i in range(2,5):
            a.fill(a.ent_med_id,f'M{i}'); a.fill(a.ent_med_name,f'Medicine {i}')
            a.fill(a.ent_med_stock,'1'); a.fill(a.ent_med_min,'2'); a.handle_save_medicine()
        assert 'INVENTORY ALERT' in a.lbl_inv_alert.opts['text']
        a.tree_med.selection_set('M2'); a.handle_select_medicine()
        a.fill(a.ent_med_stock,'2'); a.handle_save_medicine()
        # M1 was dispensed from 15 to 5, so it is also below threshold.
        assert '3 medicine(s)' in a.lbl_inv_alert.opts['text']
        assert not errors.called, errors.call_args_list
        a.handle_exit()
print('GUI constructor and callback wiring (mock widgets): PASS')

with tempfile.TemporaryDirectory() as folder:
    path = Path(folder)/'demo'
    s = v.open_store(path, demo=True)
    a = v.VCMSGUI(Widget(), s)
    assert a.ent_owner_id.get() == 'OWN-501'
    assert a.ent_pet_id.get() == 'PET-101'
    assert a.ent_pet_name.get() == 'Rex'
    assert a.ent_app_pet.get() == 'PET-101'
    assert len(a.cb_owner.opts['values']) == 8
    assert len(a.cb_owner_pet.opts['values']) == 2
    assert len(a.tree_app.get_children()) == 15
    assert len(a.tree_med.get_children()) == 5
    assert a.lbl_val_net.opts['text'] == '165.00'
    assert a.lbl_balance.opts['text'] == '0.00'
    assert a.report_labels['completed'].opts['text'] == '12'
    with patch.object(v.messagebox,'showinfo'), patch.object(v.messagebox,'showerror') as errors:
        a.cb_owner.set('OWN-502 | Demo Owner 502'); a.handle_select_owner()
        assert a.ent_owner_id.get() == 'OWN-502' and a.ent_pet_id.get() == 'PET-103'
        a.cb_owner_pet.set('PET-104 | Bella'); a.handle_select_owner_pet()
        assert a.ent_pet_name.get() == 'Bella'
        a.handle_add_pet_for_owner()
        assert a.ent_owner_id.get() == 'OWN-502' and a.ent_pet_id.get() == 'PET-117'
        a.fill(a.ent_pet_name,'Another Pet'); a.fill(a.ent_pet_age,'3'); a.handle_registration()
        assert s.data['pets']['PET-117']['owner_id'] == 'OWN-502'
        a.handle_clear_form()
        assert a.ent_owner_id.get() == 'OWN-509' and a.ent_pet_id.get() == 'PET-118'
        a.fill(a.ent_owner_name,'New Demo Owner'); a.fill(a.ent_contact,'0001234567')
        a.fill(a.ent_pet_name,'New Demo Pet'); a.fill(a.ent_pet_age,'2'); a.handle_registration()
        assert s.data['pets']['PET-118']['owner_id'] == 'OWN-509'
        assert len(a.cb_owner.opts['values']) == 9
        a.handle_clear_form(); a.fill(a.ent_owner_id,'OWN-501'); a.handle_search_owner()
        assert a.ent_pet_id.get() == 'PET-101'
        assert not errors.called, errors.call_args_list
    assert v.open_store(path, demo=True).data['pets']['PET-118']['owner_id'] == 'OWN-509'
print('Seeded GUI startup, browse owner/pet, add pet, automatic ID, persistence: PASS')
