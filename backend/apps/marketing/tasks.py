from celery import shared_task


@shared_task(name="marketing.publish_post")
def publish_post(post_id):
    from .publishing import dispatch
    dispatch(post_id)


@shared_task(name="marketing.publish_due")
def publish_due():
    from .publishing import publish_due as run
    run()
