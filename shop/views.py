from django.shortcuts import render, get_object_or_404, redirect
from django.views.generic import ListView, DetailView, CreateView, UpdateView, DeleteView
from django.contrib.auth.decorators import login_required
from django.urls import reverse_lazy
from django.contrib import messages
from django.db import transaction
from .models import Product, CartItem, Order, OrderItem
from .forms import SearchForm, ProductForm
from django.core.paginator import Paginator
from decimal import Decimal

class ProductListView(ListView):
    model = Product
    template_name = 'shop/product_list.html'
    context_object_name = 'products'
    paginate_by = 12

    def get_queryset(self):
        qs = Product.objects.all()
        q = self.request.GET.get('q')
        if q:
            qs = qs.filter(name__icontains=q)
        return qs

    def get_context_data(self, **kwargs):
        ctx = super().get_context_data(**kwargs)
        ctx['search_form'] = SearchForm(self.request.GET or None)
        return ctx

class ProductDetailView(DetailView):
    model = Product
    template_name = 'shop/product_detail.html'
    context_object_name = 'product'

@login_required
def cart_detail(request):
    items = CartItem.objects.filter(user=request.user).select_related('product')
    total = sum(item.line_total() for item in items)
    return render(request, 'shop/cart_detail.html', {'items': items, 'total': total})

@login_required
def add_to_cart(request, pk):
    if request.method != 'POST':
        return redirect('shop:product-detail', pk=pk)
    product = get_object_or_404(Product, pk=pk)
    qty = int(request.POST.get('quantity', 1))
    if qty < 1:
        messages.error(request, "Invalid quantity.")
        return redirect(product.get_absolute_url())
    if product.stock < qty:
        messages.error(request, "Not enough stock.")
        return redirect(product.get_absolute_url())

    cart_item, created = CartItem.objects.get_or_create(user=request.user, product=product)
    new_qty = cart_item.quantity + qty if not created else qty
    if new_qty > product.stock:
        messages.error(request, "Not enough stock to add that many.")
        return redirect(product.get_absolute_url())
    cart_item.quantity = new_qty
    cart_item.save()
    messages.success(request, f"Added {qty} × {product.name} to your cart.")
    return redirect('shop:cart-detail')

@login_required
def update_cart_item(request, pk):
    # pk = CartItem pk
    if request.method != 'POST':
        return redirect('shop:cart-detail')
    item = get_object_or_404(CartItem, pk=pk, user=request.user)
    qty = int(request.POST.get('quantity', 1))
    if qty < 1:
        item.delete()
        messages.success(request, "Item removed from cart.")
        return redirect('shop:cart-detail')
    if qty > item.product.stock:
        messages.error(request, "Not enough stock.")
        return redirect('shop:cart-detail')
    item.quantity = qty
    item.save()
    messages.success(request, "Cart updated.")
    return redirect('shop:cart-detail')

@login_required
def remove_cart_item(request, pk):
    if request.method != 'POST':
        return redirect('shop:cart-detail')
    item = get_object_or_404(CartItem, pk=pk, user=request.user)
    item.delete()
    messages.success(request, "Item removed from cart.")
    return redirect('shop:cart-detail')

@login_required
def checkout(request):
    if request.method == 'GET':
        # show summary
        items = CartItem.objects.filter(user=request.user).select_related('product')
        if not items:
            messages.error(request, "Your cart is empty.")
            return redirect('shop:product-list')
        total = sum(i.line_total() for i in items)
        return render(request, 'shop/checkout.html', {'items': items, 'total': total})

    # POST: perform checkout
    with transaction.atomic():
        items = CartItem.objects.select_for_update().filter(user=request.user).select_related('product')
        if not items:
            messages.error(request, "Your cart is empty.")
            return redirect('shop:product-list')

        # verify stock
        for item in items:
            if item.quantity > item.product.stock:
                messages.error(request, f"Not enough stock for {item.product.name}.")
                return redirect('shop:cart-detail')

        # create order
        total = sum(i.line_total() for i in items)
        order = Order.objects.create(user=request.user, total=total)

        for item in items:
            sku = item.product
            OrderItem.objects.create(
                order=order,
                product_name=sku.name,
                price=sku.price,
                quantity=item.quantity
            )
            # deduct stock
            sku.stock -= item.quantity
            sku.save()

        # clear cart
        items.delete()

    messages.success(request, f"Order #{order.pk} placed successfully.")
    return redirect('shop:checkout-success', pk=order.pk)

@login_required
def checkout_success(request, pk):
    order = get_object_or_404(Order, pk=pk, user=request.user)
    return render(request, 'shop/checkout_success.html', {'order': order})
