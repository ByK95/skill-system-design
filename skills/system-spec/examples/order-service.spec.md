---
name: order-service
summary: Accepts carts, creates orders, and tracks their lifecycle until payment
tags: [domain, orders]
actors: [User]
---

# order-service

> Accepts carts, creates orders, and tracks their lifecycle until payment

## Purpose

Turns a customer's cart into an order and moves it through pending → paid or cancelled. It does not handle shipping or refunds; those belong to fulfilment.

## Data

### Order

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| id | uuid | yes | | Order identifier |
| customerId | uuid | yes | | Who placed it |
| items | list<OrderItem> | yes | | Embedded line items |
| status | enum(pending\|paid\|cancelled) | yes | pending | Lifecycle state |
| total | decimal | yes | | Sum of item price × qty |

### OrderItem

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| product | ref<Product> | yes | | Product being bought |
| qty | int | yes | 1 | Quantity, at least 1 |
| price | decimal | yes | | Unit price at order time |

### Product

| Field | Type | Required | Default | Description |
|---|---|---|---|---|
| id | uuid | yes | | Product id |
| name | string | yes | | Display name |

## State

Owner: OrderStore

| Field | Type | Description |
|---|---|---|
| orders | map<uuid, Order> | All orders by id |

## Mutations

| Mutation | Input | Effect | Emits |
|---|---|---|---|
| createOrder | customerId: uuid, items: list<OrderItem> | Adds a pending order with computed total (R1, R2) | OrderCreated |
| markPaid | orderId: uuid | pending → paid (R3) | OrderPaid |
| cancelOrder | orderId: uuid | pending → cancelled (R3) | OrderCancelled |

## Components

### OrderService

Public API for placing and paying orders.

| Operation | Input | Output | Errors | Description |
|---|---|---|---|---|
| placeOrder | customerId: uuid, cart: list<OrderItem> | Order | EmptyCart | Validates and creates an order |
| pay | orderId: uuid | Order | NotFound, InvalidTransition, PaymentFailed | Charges and marks paid |

## Flows

### Place order

1. User -> OrderService.placeOrder(customerId, cart): submit cart
2. OrderService -> OrderStore.createOrder(customerId, items): persist pending order
3. OrderService -> User: return order

### Pay order

1. User -> OrderService.pay(orderId): request payment
2. OrderService -> payments.charge(total): charge the customer
3. OrderService -> OrderStore.markPaid(orderId): record payment
4. OrderService -> User: return paid order

## Rules

- **R1**: An order has at least one item and every qty ≥ 1.
- **R2**: total = Σ(item.price × item.qty), computed at creation and never edited.
- **R3**: Status moves only pending → paid or pending → cancelled.

## Interactions

| Kind | Target | Protocol | Description |
|---|---|---|---|
| calls | payments | http | POST /charges {orderId, amount}; sync, idempotent by orderId |

## Concurrency

placeOrder and pay can run concurrently for different orders; mutations on the same order are serialized by OrderStore.

## Errors

- EmptyCart: cart has no items (R1).
- InvalidTransition: violates R3; caller should re-read the order.
- PaymentFailed: payments returned an error; order stays pending.
