"""Models for the BASIC app.

"""
from django.db import models, transaction
from django.contrib.auth.models import User, Group
from django.db.models import Q
from django.db.models.functions import Lower
from django.db.models.query import QuerySet 
from django.utils import timezone

import json

# provide error handling
from .utils import ErrHandle

LONG_STRING=255
MAX_TEXT_LEN = 200

def get_current_datetime():
    """Get the current time"""
    return timezone.now()


# ===================== HELPER models ==========================


class Address(models.Model):
    """IP addresses that have been blocked"""

    # [1] The IP address itself
    ip = models.CharField("IP address", max_length = MAX_TEXT_LEN)
    # [1] The reason for blocking
    reason = models.TextField("Reason")

    # [0-1] The date when blocked
    created = models.DateTimeField(default=get_current_datetime)

    # [0-1] The path that the user has used
    path = models.TextField("Path", null=True, blank=True)

    # [0-1] The whole body of the request
    body = models.TextField("Body", null=True, blank=True)

    def __str__(self):
        sBack = self.ip
        return sBack

    def add_address(ip, request, reason):
        """Add an IP to the blocked ones"""

        bResult = True
        oErr = ErrHandle()
        try:
            if ip != "127.0.0.1":
                # Check if it is on there already
                obj = Address.objects.filter(ip=ip).first()
                if obj is None:
                    with transaction.atomic():
                        # It is not on there, so continue
                        path = request.path
                        get = request.POST if request.POST else request.GET
                        body = json.dumps(get)
                        obj = Address.objects.create(ip=ip, path=path, body=body, reason=reason)
                        if obj:
                            oErr.Status("add_address: obj={}, ip={}".format(obj.id, ip))
                        else:
                            oErr.Status("add_address: ip={} - FAILED OBJ".format(ip))
                else:
                    oErr.Status("add_address: already there")
        except:
            msg = oErr.get_error_message()
            oErr.DoError("Address/add_address")
            bResult = False

        return bResult

    def existing(ip):
        oErr = ErrHandle()
        bResult = Address.objects.filter(ip=ip).exists()
        oErr.Status("existing: ip=[{}]".format(ip))        
        return bResult

    def get_client_ip(request):
        sBack = "unknown"
        # Use REMOTE_ADDR directly unless you trust a proxy header configured by your server
        x_forwarded_for = request.META.get('HTTP_X_FORWARDED_FOR')
        if x_forwarded_for:
            sBack = x_forwarded_for.split(',')[-1].strip()
        else:
            sBack = request.META.get('REMOTE_ADDR')
        return sBack

    def is_blocked(ip, request):
        """Check if an IP address is blocked or not"""

        bResult = False
        oErr = ErrHandle()
        look_for = [
            ".php", "%3dphp", "win.ini", "/passwd", ".env", "config.ini", ".local", ".zip", "jasperserver",
            ".yml", "secrets.json", "api/.env", "admin/.env", ".svn", ".ssh", ".sql", "wordpress", "/wp/",
            "phpmyadmin"
            ]
        try:
            # Check if it is on there already
            obj = Address.objects.filter(ip__contains=ip).first()
            if obj is None:
                # Double check
                path = request.path.lower()
                if path != "/":
                    # We need to look further
                    for item in look_for:
                        if item in path:
                            # Block it
                            Address.add_address(ip, request, item)
                            bResult = True
                            break
            else:
                # It is already blocked
                bResult = True
        except:
            msg = oErr.get_error_message()
            oErr.DoError("Address/is_blocked")

        return bResult

    def rate_limiting(request):
        """Check if the address exceeds the request limit"""

        oErr = ErrHandle()
        try:
            if getattr(request, 'limited', False):
                ip = Address.get_client_ip(request)
                oErr.Status("rate_limiting: check [{}]".format(ip))
                if ip != "127.0.0.1" and not Address.existing(ip):
                    # Add this address to the blocked ones
                    Address.add_address(ip, request, "Exceeds request limit")
                    oErr.Status("WARNING: black-listing ip [{}], since it has too many requests per second".format(ip))
        except:
            msg = oErr.get_error_message()
            oErr.DoError("Address/rate-limiting")
        return True



class UserSearch(models.Model):
    """User's searches"""
    
    # [1] The listview where this search is being used
    view = models.CharField("Listview", max_length = LONG_STRING)
    # [1] The parameters used for this search
    params = models.TextField("Parameters", default="[]")    
    # [1] The number of times this search has been done
    count = models.IntegerField("Count", default=0)
    # [1] The usage history
    history = models.TextField("History", default="{}")    
    
    class Meta:
        verbose_name = "User search"
        verbose_name_plural = "User searches"

    def add_search(view, param_list, username):
        """Add or adapt search query based on the listview"""

        oErr = ErrHandle()
        obj = None
        try:
            # DOuble check
            if len(param_list) == 0:
                return obj

            params = json.dumps(sorted(param_list))
            if view[-1] == "/":
                view = view[:-1]
            history = {}
            obj = UserSearch.objects.filter(view=view, params=params).first()
            if obj == None:
                history['count'] = 1
                history['users'] = [dict(username=username, count=1)]
                obj = UserSearch.objects.create(view=view, params=params, history=json.dumps(history), count=1)
            else:
                # Get the current count
                count = obj.count
                # Adapt it
                count += 1
                obj.count = count
                # Get and adapt the history
                history = json.loads(obj.history)
                history['count'] = count
                bFound = False
                for oUser in history['users']:
                    if oUser['username'] == username:
                        # This is the count for a particular user
                        oUser['count'] += 1
                        bFound = True
                        break
                if not bFound:
                    history['users'].append(dict(username=username, count=1))
                obj.history = json.dumps(history)
                obj.save()

        except:
            msg = oErr.get_error_message()
            oErr.DoError("UserSearch/add_search")
        # Return what we found
        return obj

    def load_parameters(search_id, qd):
        """Retrieve the parameters for the search with the indicated id"""

        oErr = ErrHandle()
        try:
            obj = UserSearch.objects.filter(id=search_id).first()
            if obj != None:
                param_list = json.loads(obj.params)
                for param_str in param_list:
                    arParam = param_str.split("=")
                    if len(arParam) == 2:
                        k = arParam[0]
                        v = arParam[1]
                        qd[k] = v
        except:
            msg = oErr.get_error_message()
            oErr.DoError("UserSearch/load_parameters")
        # Return what we found
        return qd


class ViewInfo(models.Model):
    """View-specific information"""

    # [1] The list of id's as a JSON field
    idlist = models.TextField("List of ids", default="[]")

    def __str__(self):
        sBack = "{}".format(self.id)
        return sBack

    def get_list(id_list):
        """Get or create an entry with this list"""

        # Turn list into string
        sList = json.dumps(id_list)
        # Try to find it
        obj = ViewInfo.objects.filter(idlist=sList).first()
        if obj is None:
            # Need to create it
            obj = ViewInfo.objects.create(idlist=sList)
        # Return the object
        return obj


class UserHelp(models.Model):
    """Use this id to identify visitors and serve them"""

    # [1] And a date: the date of saving this relation
    created = models.DateTimeField(default=get_current_datetime)
    # [0-1] The view information
    view = models.ForeignKey(ViewInfo, blank=True, null=True, on_delete=models.SET_NULL, related_name="view_lists")

    def __str__(self):
        sBack = "{}".format(self.id)
        return sBack

    def get_list(self):
        """Get the list of ID's associated with me"""

        lBack = []
        if not self.view is None:
            sIdList = self.view.idlist
            # Turn into object
            lBack = json.loads(sIdList)
        return lBack 

    def process(id_list):
        """Create a new userhelp object with this idlist"""

        oErr = ErrHandle()
        obj = None
        try:
            viewinfo = ViewInfo.get_list(id_list)
            obj = UserHelp.objects.create(view=viewinfo)
        except:
            msg = oErr.get_error_message()
            oErr.DoError("process")
        # Return what we created
        return obj

